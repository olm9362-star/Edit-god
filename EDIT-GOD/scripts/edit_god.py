#!/usr/bin/env python3
"""EDIT GOD command centre.

    python scripts/edit_god.py run --reference ref.mp4 --source clip.mp4 \\
        --music track.mp3 --character "Gojo" --traits "space,energy"

    python scripts/edit_god.py status --session 20261226T101500Z-demo
    python scripts/edit_god.py memory --feedback "gostei, mas quero mais velocity e menos flashes"
    python scripts/edit_god.py profile --analyze analysis.json --name "ref"
    python scripts/edit_god.py research --add findings.json --show
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core import character as character_mod  # noqa: E402
from core import (creative_engine, memory as memory_mod, music as music_mod,  # noqa: E402
                  orchestrator, research as research_mod, style_profile)
from core.paths import PROFILES_DIR, workspace_dir  # noqa: E402
from scripts._bootstrap import guard, print_json, settings_from_args  # noqa: E402


def _session(args, settings) -> orchestrator.Session:
    if getattr(args, "session", None):
        path = orchestrator.find_session(
            workspace_dir(args.workspace, settings.get("workspace_root")), args.session)
        return orchestrator.Session.load(path, settings)
    return orchestrator.Session(workspace=args.workspace, label=args.label,
                                mode=args.mode or settings.get("mode_default", "creator"),
                                settings=settings)


def cmd_run(args, settings) -> int:
    session = _session(args, settings)
    overrides = {}
    for pair in args.override or []:
        key, _, value = pair.partition("=")
        try:
            value = float(value) if "." in value else int(value)
        except ValueError:
            pass
        overrides[key] = value

    def progress(stage: str, fraction: float) -> None:
        if not args.quiet:
            print(f"\r[{fraction * 100:5.1f}%] {stage:<40}", end="", flush=True)

    result = session.run(
        references=args.reference, sources=args.source, music=args.music,
        character_brief=({"name": args.character,
                          "traits": [t for t in (args.traits or "").split(",") if t.strip()],
                          "brief": args.character_brief or ""} if args.character else None),
        profiles=args.profile, overrides=overrides, split_shots=args.split_shots,
        revise=not args.no_revise, progress=progress,
    )
    if not args.quiet:
        print()
    if args.json:
        print_json(result)
    else:
        print(session.stage_report())
        if result.get("error"):
            print(f"\nstopped: {result['error']}")
        if result.get("results", {}).get("render"):
            print(f"\nvideo: {result['results']['render']['output']}")
        if result.get("stages", {}).get("deliver") == "done":
            print(f"report: {session.dir / 'artifacts' / 'deliver' / 'EDIT_GOD_REPORT.md'}")
    return 0 if result.get("stages", {}).get("render") == "done" else 1


def cmd_status(args, settings) -> int:
    session = _session(args, settings)
    if args.json:
        print_json(session.to_dict())
    else:
        print(session.stage_report())
        print(f"session dir: {session.dir}")
    return 0


def cmd_sessions(args, settings) -> int:
    workspace = workspace_dir(args.workspace, settings.get("workspace_root"))
    sessions = orchestrator.list_sessions(workspace)
    if args.json:
        print_json(sessions)
        return 0
    if not sessions:
        print("no sessions yet")
        return 0
    for entry in sessions:
        done = sum(1 for status in entry["stages"].values() if status == "done")
        print(f"{entry['id']}  mode={entry['mode']}  {done}/{len(entry['stages'])} stages")
    return 0


def _emit(args, payload: dict, lines: list[str]) -> int:
    """Print machine-readable JSON or the human lines, never both."""
    if args.json:
        print_json(payload)
    else:
        for line in lines:
            print(line)
    return 0


def cmd_memory(args, settings) -> int:
    path = workspace_dir(args.workspace, settings.get("workspace_root")) / "memory" / "memory.json"
    memory = memory_mod.Memory(path)
    payload: dict = {"file": str(path)}
    lines: list[str] = []
    if args.feedback:
        result = memory.apply_feedback(args.feedback).to_dict()
        payload["feedback"] = result
        lines.append(json.dumps(result, indent=2, ensure_ascii=False))
    if args.set:
        payload["dial"] = memory.set_dial(args.set[0], float(args.set[1]), "cli")
        lines.append(f"dial: {payload['dial']}")
    if args.favourite_creator:
        payload["creator"] = memory.favourite_creator(args.favourite_creator)
        lines.append(f"creator: {payload['creator']}")
    if args.approve_music:
        payload["music"] = memory.approve_music(args.approve_music)
        lines.append(f"music: {payload['music']}")
    if args.rating:
        edit, _, score = args.rating.partition("=")
        payload["rating"] = memory.add_rating(edit, int(score), args.rating_note or "")
        lines.append(f"rating: {payload['rating']}")
    if args.forget:
        payload["forgot"] = memory.forget(args.forget)
        lines.append(f"forgot: {payload['forgot']}")
    if args.reset:
        memory.reset()
        payload["reset"] = True
        lines.append("memory reset")
    memory.save()
    payload["dials"] = memory.dials
    payload["data"] = memory.data
    payload["summary"] = memory.summary()
    lines.extend([memory.summary(), f"file: {path}"])
    return _emit(args, payload, lines)


def cmd_music(args, settings) -> int:
    candidates = []
    if args.analyse:
        candidates = music_mod.analyse_local(args.analyse, settings)
    for item in args.external or []:
        candidates.append(music_mod.external_candidate(
            title=item, source=args.source_url, url=args.source_url,
            licence=args.licence or "unknown"))
    if not candidates:
        print("nothing to analyse: pass --analyse file.mp3")
        return 0
    ranked = music_mod.rank(candidates, target_bpm=args.target_bpm,
                            target_duration=args.target_duration,
                            target_energy=args.target_energy)
    payload = {"candidates": [c.to_dict() for c in ranked],
               "pick": music_mod.plateau(ranked),
               "notes": music_mod.platform_notes()}
    if args.json:
        print_json(payload)
        return 0
    for candidate in ranked:
        print(f"{candidate.score:6.1f}  {candidate.title}"
              f"{' — ' + candidate.artist if candidate.artist else ''}")
        for reason in candidate.reasons:
            print(f"        · {reason}")
        for warning in candidate.warnings:
            print(f"        ⚠ {warning}")
    print(f"\n{payload['pick']['note']}")
    return 0


def cmd_research(args, settings) -> int:
    session = _session(args, settings)
    json_payload: dict = {}
    exit_code = 0
    if args.add:
        summary = session.add_research(from_file=args.add)
        json_payload["added"] = summary
        if summary.get("rejected"):
            for item in summary["rejected"]:
                print(f"REJECTED: {item['title'] or '?'} — {item['reason']}",
                      file=sys.stderr)
            if not summary.get("accepted"):
                # nothing citable was supplied: do not pretend the ledger grew
                exit_code = 2
        if not args.json:
            print(json.dumps(summary, indent=2))
    if args.search_results:
        payload = json.loads(Path(args.search_results).read_text(encoding="utf-8"))
        entries = research_mod.from_search_results(payload, kind=args.kind or "trend")
        summary = session.add_research(items=entries)
        json_payload["recorded"] = summary
        if not args.json:
            print(json.dumps(summary, indent=2))
    if args.show and not args.json:
        print(session.ledger.to_markdown())
    json_payload["summary"] = session.ledger.summary()
    json_payload["findings"] = [entry.to_dict() for entry in session.ledger.findings]
    if args.json:
        _emit(args, json_payload, [])
    elif not (args.add or args.search_results or args.show):
        print(json.dumps(json_payload["summary"], indent=2))
    return exit_code


def cmd_profile(args, settings) -> int:
    directory = Path(args.dir) if args.dir else (
        PROFILES_DIR / ("characters" if args.character else "creators"))
    if args.list:
        if args.character:
            entries = [profile.to_dict() for profile in character_mod.load_all(directory)]
            lines = [f"{profile.id:<24} {profile.name} — traits {profile.traits}"
                     for profile in character_mod.load_all(directory)]
        else:
            entries = style_profile.load_all(directory)
            lines = [f"{profile.get('id'):<24} {profile.get('name')} — "
                     f"verified={profile.get('verified')} "
                     f"{'; '.join(profile.get('signature', [])[:2])}"
                     for profile in entries]
        return _emit(args, {"directory": str(directory), "profiles": entries}, lines)
    if args.show:
        found = (character_mod.find(directory, args.show) if args.character
                 else style_profile.find(directory, args.show))
        if not found:
            print(f"profile '{args.show}' not found in {directory}")
            return 4
        data = found.to_dict() if hasattr(found, "to_dict") else found
        return _emit(args, data, [json.dumps(data, indent=2, ensure_ascii=False)])
    if args.analyze:
        report = json.loads(Path(args.analyze).read_text(encoding="utf-8"))
        profile = style_profile.from_analysis(report, name=args.name or Path(args.analyze).stem,
                                              creator=args.creator)
        problems = style_profile.validate(profile)
        if problems:
            print("invalid profile:", problems)
            return 2
        path = style_profile.save(profile, directory)
        return _emit(args, {"saved": str(path), "profile": profile},
                     [f"profile saved: {path}"] +
                     [f"  · {line}" for line in profile["signature"]])
    if args.fuse:
        profiles = [style_profile.load(p) for p in args.fuse]
        fused = style_profile.fuse(profiles, name=args.name or "fusion")
        path = style_profile.save(fused, directory)
        return _emit(args, {"saved": str(path), "profile": fused},
                     [f"fused profile saved: {path}"] +
                     [f"  · {line}" for line in fused["signature"]])
    if args.evolve:
        base = style_profile.load(args.evolve)
        evolved = style_profile.evolve(base, name=args.name)
        path = style_profile.save(evolved, directory)
        return _emit(args, {"saved": str(path), "profile": evolved},
                     [f"evolved profile saved: {path}"])
    if args.character_traits:
        profile = character_mod.derive(args.name or "subject",
                                      [t for t in args.character_traits.split(",")])
        path = character_mod.save(profile, directory)
        return _emit(args, {"saved": str(path), "character": profile.to_dict()},
                     [f"character profile saved: {path}"] +
                     [f"  · {line}" for line in profile.reasoning])
    message = "nothing to do: use --list, --show, --analyze, --fuse, --evolve or --traits"
    return _emit(args, {"error": message}, [message])


def cmd_faz(args, settings) -> int:
    from scripts.faz import main as faz_main

    forwarded = list(args.pedido)
    if args.workspace:
        forwarded += ["--workspace", str(args.workspace)]
    if args.settings:
        forwarded += ["--settings", str(args.settings)]
    if args.json:
        forwarded.append("--json")
    return faz_main(forwarded)


def _faz_passthrough(argv: list[str]) -> int:
    """Route everything after `faz` to the natural-language entry point.

    argparse cannot mix a REMAINDER positional with flags that belong to the
    delegated parser, so the hand-off happens before parsing.
    """
    from scripts.faz import main as faz_main

    index = argv.index("faz")
    head, tail = argv[:index], argv[index + 1:]
    forwarded = list(tail)
    for flag in ("--workspace", "--settings"):
        if flag in head:
            forwarded += [flag, head[head.index(flag) + 1]]
    if "--json" in head:
        forwarded.append("--json")
    return guard(lambda: faz_main(forwarded))


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if "faz" in argv:
        return _faz_passthrough(argv)
    parser = argparse.ArgumentParser(
        description="EDIT GOD — autonomous AI video editing intelligence",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__)
    parser.add_argument("--workspace", default=None)
    parser.add_argument("--settings", default=None)
    parser.add_argument("--json", action="store_true")
    sub = parser.add_subparsers(dest="command", required=True)

    run = sub.add_parser("run", help="run the full flow")
    run.add_argument("--reference", action="append", default=[])
    run.add_argument("--source", action="append", default=[])
    run.add_argument("--music", action="append", default=[])
    run.add_argument("--character", default=None)
    run.add_argument("--character-brief", default=None)
    run.add_argument("--traits", default="")
    run.add_argument("--profile", action="append", default=[],
                     help="creator DNA profile file or name in profiles/creators")
    run.add_argument("--split-shots", action="store_true")
    run.add_argument("--no-revise", action="store_true")
    run.add_argument("--override", action="append", default=[], metavar="KEY=VALUE")
    run.add_argument("--label", default=None)
    run.add_argument("--session", default=None)
    run.add_argument("--mode", default=None, choices=list(orchestrator.MODES))
    run.add_argument("--fps", type=int, default=None)
    run.add_argument("--width", type=int, default=None)
    run.add_argument("--height", type=int, default=None)
    run.add_argument("--quiet", action="store_true")
    run.set_defaults(func=cmd_run)

    status = sub.add_parser("status", help="show a session's stages")
    status.add_argument("--session", default=None)
    status.add_argument("--label", default=None)
    status.add_argument("--mode", default=None, choices=list(orchestrator.MODES))
    status.set_defaults(func=cmd_status)

    sessions = sub.add_parser("sessions", help="list sessions")
    sessions.set_defaults(func=cmd_sessions)

    memory = sub.add_parser("memory", help="creator memory")
    memory.add_argument("--feedback", default=None)
    memory.add_argument("--set", nargs=2, metavar=("DIAL", "VALUE"))
    memory.add_argument("--favourite-creator", default=None)
    memory.add_argument("--approve-music", default=None)
    memory.add_argument("--rating", default=None, metavar="EDIT=SCORE")
    memory.add_argument("--rating-note", default=None)
    memory.add_argument("--forget", default=None)
    memory.add_argument("--reset", action="store_true")
    memory.set_defaults(func=cmd_memory)

    music = sub.add_parser("music", help="measure and rank music candidates")
    music.add_argument("--analyse", action="append", default=[])
    music.add_argument("--external", action="append", default=[])
    music.add_argument("--source-url", default=None)
    music.add_argument("--licence", default=None)
    music.add_argument("--target-bpm", type=float, default=None)
    music.add_argument("--target-duration", type=float, default=None)
    music.add_argument("--target-energy", type=float, default=None)
    music.set_defaults(func=cmd_music)

    research = sub.add_parser("research", help="sourced research ledger")
    research.add_argument("--add", default=None, help="JSON file of findings")
    research.add_argument("--search-results", default=None,
                          help="JSON array of real search results to record")
    research.add_argument("--kind", default="trend")
    research.add_argument("--show", action="store_true")
    research.add_argument("--label", default=None)
    research.add_argument("--session", default=None)
    research.add_argument("--mode", default=None, choices=list(orchestrator.MODES))
    research.set_defaults(func=cmd_research)

    profile = sub.add_parser("profile", help="creator DNA / character profiles")
    profile.add_argument("--list", action="store_true")
    profile.add_argument("--show", default=None)
    profile.add_argument("--analyze", default=None, help="analysis.json to convert")
    profile.add_argument("--fuse", action="append", default=None)
    profile.add_argument("--evolve", default=None)
    profile.add_argument("--character-traits", dest="character_traits", default=None)
    profile.add_argument("--character", action="store_true",
                         help="operate on profiles/characters")
    profile.add_argument("--name", default=None)
    profile.add_argument("--creator", default=None)
    profile.add_argument("--dir", default=None)
    profile.set_defaults(func=cmd_profile)

    #: the friendly entry point: one sentence, everything else inferred
    faz = sub.add_parser("faz", help="make an edit from one sentence (pt-BR friendly)",
                         description="one sentence → plan, timeline, render, QC. "
                                     "Everything after `faz` goes to scripts/faz.py.")
    faz.add_argument("pedido", nargs="*",
                     help="your request, e.g. \"Faz uma edit do Arthur Morgan com o "
                          "John Marston, essa música, do mesmo jeito da referência\"")
    faz.set_defaults(func=cmd_faz)

    args = parser.parse_args(argv)
    settings = settings_from_args(args)
    return args.func(args, settings)


if __name__ == "__main__":
    raise SystemExit(guard(lambda: main()))
