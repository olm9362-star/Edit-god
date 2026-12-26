#!/usr/bin/env python3
"""EDIT GOD — one sentence, one edit.

    python scripts/faz.py "Faz uma edit do Arthur Morgan com o John Marston, \
essa música, do mesmo jeito da referência, na parte do 'you my brother'"

Media is picked up from ``entrada/`` (or pass --ref / --musica / --clipe). The
sentence is parsed into names, a quoted focus phrase, a style-match intent and a
duration; whatever it does not say falls back to documented defaults, and the
tool prints exactly what it understood **before** rendering.

    python scripts/faz.py "..." --plano          # plan + timeline only
    python scripts/faz.py "..." --musica-de 62   # start the track at 1:02
    python scripts/faz.py "..." --json           # machine-readable result
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core import nlu, orchestrator  # noqa: E402
from core.paths import SKILL_ROOT, workspace_dir  # noqa: E402
from scripts._bootstrap import guard, print_json, settings_from_args  # noqa: E402

DEFAULT_INBOX = SKILL_ROOT / "entrada"
VERTICAL = {"width": 1080, "height": 1920, "fps": 30}
HORIZONTAL = {"width": 1920, "height": 1080, "fps": 30}
SQUARE = {"width": 1080, "height": 1080, "fps": 30}


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="make an edit from one sentence (pt-BR friendly)",
        formatter_class=argparse.ArgumentDefaultsHelpFormatter)
    parser.add_argument("pedido", nargs="+",
                        help="the request in your own words (quotes optional)")
    parser.add_argument("--ref", "--reference", dest="references", action="append",
                        default=[], help="reference edit to copy the style from")
    parser.add_argument("--musica", "--music", dest="music", action="append", default=[],
                        help="music track")
    parser.add_argument("--clipe", "--source", dest="sources", action="append",
                        default=[], help="footage clip (repeatable)")
    parser.add_argument("--entrada", "--inbox", dest="inbox", default=str(DEFAULT_INBOX),
                        help="folder to auto-detect media from")
    parser.add_argument("--perfil", "--profile", dest="profiles", action="append",
                        default=[], help="creator DNA profile (file or name) to match")
    parser.add_argument("--personagem", default=None,
                        help="override the detected subject name")
    parser.add_argument("--frase", default=None,
                        help="text to put on screen (defaults to the quoted phrase)")
    parser.add_argument("--frase-em", type=float, default=None, metavar="SEGUNDOS",
                        help="show the phrase at this second (default: the climax)")
    parser.add_argument("--frase-dur", type=float, default=None, metavar="SEGUNDOS",
                        help="hold the phrase for this long (default 2.2s)")
    parser.add_argument("--duracao", type=float, default=None,
                        help="target duration in seconds")
    parser.add_argument("--musica-de", type=float, default=None, metavar="SEGUNDOS",
                        help="start the track at this second (beat grid is re-measured)")
    parser.add_argument("--modo", choices=("analyst", "creator", "godmode",
                                           "experimental"), default=None)
    parser.add_argument("--horizontal", action="store_true",
                        help="16:9 instead of 9:16")
    parser.add_argument("--quadrado", "--square", dest="square", action="store_true",
                        help="1:1 (1080x1080) instead of 9:16")
    parser.add_argument("--plano", action="store_true",
                        help="stop after the plan/timeline (no render)")
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--quiet", action="store_true")
    parser.add_argument("--settings", default=None)
    parser.add_argument("--workspace", default=None)
    parser.add_argument("--label", default=None)
    return parser


def expand_media(paths, extensions) -> list[Path]:
    """A folder means 'everything inside it' — not a single unreadable clip."""
    out: list[Path] = []
    for item in paths:
        path = Path(item).expanduser()
        if path.is_dir():
            inside = sorted(p for p in path.iterdir()
                            if p.is_file() and p.suffix.lower() in extensions)
            out.extend(inside)
        else:
            out.append(path)
    # de-dupe while keeping order
    seen: set[str] = set()
    unique: list[Path] = []
    for path in out:
        key = str(path.resolve()) if path.exists() else str(path)
        if key not in seen:
            seen.add(key)
            unique.append(path)
    return unique


def resolve_media(args, brief: nlu.Brief) -> dict[str, list[Path]]:
    """Explicit flags win; otherwise auto-detect inside the inbox.

    Folders given with --clipe/--musica/--ref are expanded to the media they
    contain, so "use this folder of clips" works the way people expect.
    """
    found = nlu.discover_inputs(args.inbox)
    video_ext = nlu.VIDEO_EXTENSIONS
    audio_ext = nlu.AUDIO_EXTENSIONS
    references = expand_media(args.references, video_ext) or found["references"]
    sources = expand_media(args.sources, video_ext) or found["sources"]
    music = expand_media(args.music, audio_ext) or found["music"]
    return {"references": references, "sources": sources, "music": music}


def explain(brief: nlu.Brief, media: dict[str, list[Path]], media_format: dict,
            mode: str, music_from: float | None) -> list[str]:
    lines = ["entendi assim:"]
    if brief.characters:
        head = brief.subject or "?"
        extra = [name for name in brief.partners]
        lines.append(f"  personagem : {head}" + (f" + {', '.join(extra)}" if extra else ""))
    else:
        lines.append("  personagem : (não achei um nome — use --personagem \"Nome\")")
    if brief.focus_phrase:
        lines.append(f"  trecho     : \"{brief.focus_phrase}\" → vira texto na tela")
    lines.append("  referência : " + (", ".join(p.name for p in media["references"])
                                       if media["references"] else
                                       "nenhuma (estilo original, sem style match)"))
    lines.append("  música     : " + (", ".join(p.name for p in media["music"])
                                       if media["music"] else "nenhuma"))
    if music_from:
        lines.append(f"               a partir de {music_from:g}s")
    lines.append(f"  clipes     : {len(media['sources'])} "
                 + (f"({', '.join(p.name for p in media['sources'][:4])}"
                    + ("…" if len(media["sources"]) > 4 else "") + ")"
                    if media["sources"] else "(nenhum)"))
    lines.append(f"  formato    : {media_format['width']}x{media_format['height']} "
                 f"@ {media_format['fps']}fps"
                 f" · duração {brief.duration:g}s" if brief.duration else
                 f"  formato    : {media_format['width']}x{media_format['height']} "
                 f"@ {media_format['fps']}fps · duração automática")
    style = []
    if brief.wants_style_match:
        style.append("style match (mesmo jeito)")
    if brief.wants_same_transitions:
        style.append("mesmas transições")
    lines.append(f"  estilo     : {', '.join(style) if style else 'livre'}")
    lines.append(f"  modo       : {mode}")
    for note in brief.notes:
        lines.append(f"  nota       : {note}")
    return lines


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    text = " ".join(args.pedido).strip()
    brief = nlu.parse(text)
    if args.personagem:
        brief.subject = args.personagem
        brief.partners = [name for name in brief.partners
                          if name.lower() != args.personagem.lower()]
    if args.duracao:
        brief.duration = args.duracao
    if args.frase:
        brief.focus_phrase = args.frase
    if args.horizontal:
        brief.orientation = "horizontal"
    if args.square:
        brief.orientation = "square"

    settings = settings_from_args(args)
    media = resolve_media(args, brief)
    mode = args.modo or ("creator" if args.plano else "godmode")

    if not media["sources"]:
        print("não achei nenhum clipe para cortar.", file=sys.stderr)
        print(f"joga os arquivos em {args.inbox}/ (ou use --clipe arquivo.mp4).", file=sys.stderr)
        print("nomes que ele reconhece: referencia/ref/estilo → referência, "
              "musica/som/track → música, o resto → clipe.", file=sys.stderr)
        raise FileNotFoundError(str(args.inbox))
    if not brief.subject:
        print("não achei o nome do personagem na frase.", file=sys.stderr)
        print('manda assim: ... "Faz uma edit do Arthur Morgan com o John Marston" '
              'ou use --personagem "Arthur Morgan"', file=sys.stderr)
        return 2

    media_format = {"horizontal": HORIZONTAL, "square": SQUARE}.get(
        brief.orientation, VERTICAL)
    overrides: dict = dict(media_format)
    if brief.duration:
        overrides["duration"] = float(brief.duration)
    if args.musica_de:
        overrides["music_offset"] = float(args.musica_de)
    if brief.wants_style_match:
        overrides["style_mode"] = "style_match"
    if brief.focus_phrase:
        # the phrase becomes on-screen text at the peak, or at --frase-em seconds
        focus: dict = {"text": brief.focus_phrase}
        if args.frase_em is not None:
            focus["at"] = float(args.frase_em)
        if args.frase_dur is not None:
            focus["hold"] = float(args.frase_dur)
        overrides["focus_text"] = focus

    session = orchestrator.Session(workspace=args.workspace, label=args.label or "faz",
                                   mode=mode, settings=settings)

    human = not args.quiet and not args.json
    if human:
        for line in explain(brief, media, media_format, mode, args.musica_de):
            print(line)
        print(f"\nrunning… (sessão {session.id})\n")

    def progress(stage: str, fraction: float) -> None:
        if human:
            print(f"\r[{fraction * 100:5.1f}%] {stage:<38}", end="", flush=True)

    result = session.run(
        references=media["references"],
        profiles=args.profiles or None,
        sources=media["sources"],
        music=media["music"],
        character_brief={"name": brief.subject, "traits": brief.traits(),
                         "brief": text},
        overrides=overrides,
        revise=mode in ("godmode", "experimental"),
        progress=progress,
    )
    if human:
        print()

    payload = {
        "pedido": text,
        "brief": brief.to_dict(),
        "media": {key: [str(p) for p in value] for key, value in media.items()},
        "session": session.id,
        "session_dir": str(session.dir),
        "mode": mode,
        "stages": result.get("stages", {}),
        "error": result.get("error"),
        "results": result.get("results", {}),
    }
    render_info = (result.get("results") or {}).get("render") or {}
    quality = (result.get("results") or {}).get("quality") or {}
    if render_info.get("output"):
        payload["video"] = render_info["output"]
    if quality.get("score") is not None:
        payload["quality_score"] = quality.get("score")

    if args.json:
        print_json(payload)
    elif human:
        _print_summary(session, result, payload)

    if payload.get("error"):
        return 2
    if mode in ("analyst", "creator") or args.plano:
        return 0
    return 0 if result.get("stages", {}).get("render") == "done" else 1


def _print_summary(session, result: dict, payload: dict) -> None:
    stages = result.get("stages", {})
    icons = {"done": "✓", "skipped": "-", "blocked": "!", "failed": "✗", "pending": "·"}
    print(f"pronto — sessão {session.id} ({payload['mode']})")
    for name, status in stages.items():
        detail = session.stages[name].detail
        print(f"  {icons.get(status, '·')} {name:<10} {status:<8} {detail[:88]}")
    if payload.get("video"):
        print(f"\nvídeo   : {payload['video']}")
    if payload.get("quality_score") is not None:
        print(f"qualidade: {payload['quality_score']}/100")
    print(f"pasta   : {session.dir}")
    if payload.get("error"):
        print(f"\nparou: {payload['error']}")
    timeline = Path(session.dir) / "artifacts" / "timeline" / "timeline.json"
    if timeline.exists() and not payload.get("video"):
        print(f"timeline : {timeline}")
        print("renderizar: python scripts/render_video.py "
              f"{timeline} --out {Path(session.dir) / 'render' / 'final.mp4'}")


if __name__ == "__main__":
    raise SystemExit(guard(lambda: main()))
