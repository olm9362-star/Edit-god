#!/usr/bin/env python3
"""EDIT GOD — look at an edit that lives in a repo (or a folder).

    python scripts/olhar.py https://github.com/usuario/Edits
    python scripts/olhar.py ~/Downloads/edit_arthur.mp4
    python scripts/olhar.py https://github.com/usuario/Edits --musica are_you_lonely.mp3 --fazer

It clones (or reads) the target, picks the video, measures it with the universal
analyzer, turns that measurement into reusable creator DNA and prints the exact
command that reproduces the style on other footage. With ``--fazer`` it runs that
edit immediately (needs ``--musica``).

Nothing is uploaded anywhere and the source file is never modified.
"""

from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path
from urllib.parse import urlparse

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core import analysis, nlu, style_profile  # noqa: E402
from core.paths import PROFILES_DIR, workspace_dir  # noqa: E402
from scripts._bootstrap import guard, print_json, settings_from_args  # noqa: E402

VIDEO_EXTENSIONS = nlu.VIDEO_EXTENSIONS
GITHUB_RE = re.compile(r"^(?:https?://)?(?:www\.)?github\.com/([^/]+)/([^/#?]+)")
DIAGNOSIS = {
    404: "o repositório não existe (ou está privado e o app do GitHub não foi "
         "autorizado nele)",
    403: "o app do GitHub não tem permissão para este repositório — autorize-o em "
         "GitHub → Settings → Applications → Configure → Repository access",
    401: "autenticação do GitHub expirada — reconecte o GitHub na Arena",
}


def parse_github(url: str) -> tuple[str, str] | None:
    match = GITHUB_RE.match(url.strip())
    if not match:
        return None
    owner, repo = match.group(1), match.group(2).removesuffix(".git")
    return owner, repo


def github_probe(owner: str, repo: str) -> dict:
    """Ask the API why a repo cannot be read, so the message is actionable."""
    gh = shutil.which("gh")
    if not gh:
        return {"ok": False, "status": None,
                "detail": "gh não está instalado; não consigo diagnosticar a URL"}
    proc = subprocess.run([gh, "api", f"repos/{owner}/{repo}"],
                          capture_output=True, text=True, timeout=60)
    if proc.returncode == 0:
        data = json.loads(proc.stdout or "{}")
        return {"ok": True, "status": 200, "visibility": data.get("visibility"),
                "size_kb": data.get("size"), "default_branch": data.get("default_branch")}
    message = (proc.stderr or proc.stdout or "erro desconhecido").strip()
    status = None
    found = re.search(r"HTTP (\d{3})", message)
    if found:
        status = int(found.group(1))
    detail = DIAGNOSIS.get(status or 0, message.splitlines()[0][:200])
    if status == 403 and _html_status(f"https://github.com/{owner}/{repo}") == 404:
        detail = ("o repositório não existe com esse nome, ou é privado e o app do "
                  "GitHub não foi autorizado nele (a API respondeu 403 e a página, 404)")
    return {"ok": False, "status": status, "detail": detail}


def _html_status(url: str) -> int | None:
    """Best-effort anonymous check used only to sharpen the diagnosis."""
    curl = shutil.which("curl")
    if not curl:
        return None
    try:
        proc = subprocess.run([curl, "-s", "-o", "/dev/null", "-m", "12",
                               "-w", "%{http_code}", url],
                              capture_output=True, text=True, timeout=30)
        return int((proc.stdout or "").strip() or 0) or None
    except (ValueError, subprocess.SubprocessError):
        return None


def clone(repo_url: str, dest: Path) -> tuple[bool, str]:
    if dest.exists():
        shutil.rmtree(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    git = shutil.which("git")
    if not git:
        return False, "git não está instalado"
    proc = subprocess.run([git, "clone", "--depth", "1", repo_url, str(dest)],
                          capture_output=True, text=True, timeout=900)
    if proc.returncode == 0:
        return True, ""
    return False, (proc.stderr or proc.stdout).strip().splitlines()[-1][:300]


def _dominant_transition(report: dict) -> str | None:
    counts = (report.get("techniques", {}).get("transitions") or {}).get("counts") or {}
    if not counts:
        return None
    return max(counts, key=lambda kind: counts[kind])


def find_videos(folder: Path) -> list[Path]:
    files = [path for path in folder.rglob("*")
             if path.is_file() and path.suffix.lower() in VIDEO_EXTENSIONS]
    # biggest file first: an edit is usually the heaviest artefact in such a repo
    return sorted(files, key=lambda path: path.stat().st_size, reverse=True)


def resolve_target(alvo: str, destino: Path) -> tuple[Path | None, dict]:
    """Return a folder holding the media plus a diagnosis dict."""
    parsed = parse_github(alvo)
    if parsed:
        owner, repo = parsed
        url = f"https://github.com/{owner}/{repo}"
        info = github_probe(owner, repo)
        if not info["ok"]:
            return None, {"kind": "github", "url": url, "ok": False,
                          "status": info.get("status"), "detail": info["detail"]}
        ok, error = clone(url, destino / f"{owner}__{repo}")
        if not ok:
            return None, {"kind": "github", "url": url, "ok": False,
                          "status": None, "detail": f"clone falhou: {error}"}
        return destino / f"{owner}__{repo}", {"kind": "github", "url": url, "ok": True,
                                              "probe": info}
    path = Path(alvo).expanduser()
    if path.is_file():
        return (path.parent, {"kind": "file", "url": str(path), "ok": True,
                              "only": path.name})
    if path.is_dir():
        return path, {"kind": "dir", "url": str(path), "ok": True}
    return None, {"kind": "path", "url": str(path), "ok": False, "status": 404,
                  "detail": f"caminho não encontrado: {path}"}


def analyse_and_profile(video: Path, out_dir: Path, settings: dict,
                        name: str | None, profile_dir: Path) -> dict:
    options = analysis.AnalysisOptions(
        sample_width=int((settings.get("analysis") or {}).get("sample_width", 96)),
        sample_fps=float((settings.get("analysis") or {}).get("sample_fps", 8.0)))
    report = analysis.analyze(video, out_dir, options, settings=settings)
    profile = style_profile.from_analysis(
        report, name=name or f"{video.stem} (measured)", creator=video.stem)
    if name:
        # --nome also decides the file name, so the printed path is predictable
        slug = re.sub(r"[^a-z0-9]+", "-", name.strip().lower()).strip("-") or "profile"
        profile["id"] = slug
    problems = style_profile.validate(profile)
    if problems:
        raise ValueError("measured profile is invalid: " + "; ".join(problems))
    saved = style_profile.save(profile, profile_dir)
    return {"report": report, "profile": profile, "profile_path": saved}


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="look at an edit from a GitHub repo, file or folder",
        formatter_class=argparse.ArgumentDefaultsHelpFormatter)
    parser.add_argument("alvo", help="github URL, video file or folder")
    parser.add_argument("--musica", "--music", dest="music", default=None,
                        help="music track for the edit you want to make")
    parser.add_argument("--nome", default=None, help="profile name")
    parser.add_argument("--perfil-dir", dest="profile_dir", default=str(PROFILES_DIR / "creators"))
    parser.add_argument("--clipe", "--source", dest="sources", action="append", default=[],
                        help="footage for the new edit (repeatable)")
    parser.add_argument("--frase", default=None, help="text to put on screen")
    parser.add_argument("--musica-de", type=float, default=None, metavar="SEGUNDOS",
                        help="start the track at this second")
    parser.add_argument("--duracao", type=float, default=None)
    parser.add_argument("--personagem", default=None, help="subject for the new edit")
    parser.add_argument("--fazer", action="store_true",
                        help="run the style-matched edit right after measuring")
    parser.add_argument("--plano", action="store_true", help="with --fazer: plan only")
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--settings", default=None)
    parser.add_argument("--workspace", default=None)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    settings = settings_from_args(args)
    root = workspace_dir(args.workspace, settings.get("workspace_root"))
    destino = root / "refs"
    folder, diagnosis = resolve_target(args.alvo, destino)
    if folder is None:
        print(f"não consegui abrir {args.alvo}", file=sys.stderr)
        print(f"  motivo: {diagnosis.get('detail')}", file=sys.stderr)
        if diagnosis.get("status") == 404:
            print("  opções: anexar o vídeo direto no chat, ou subir o arquivo num "
                  "repositório que o app do GitHub já enxerga.", file=sys.stderr)
        return 4

    videos = find_videos(folder)
    if diagnosis.get("only"):
        videos = [path for path in videos if path.name == diagnosis["only"]]
    videos = [path for path in videos if path.name.lower() not in {"cover.mp4"}]
    if not videos:
        print(f"nenhum vídeo em {folder}", file=sys.stderr)
        return 4
    video = videos[0]

    if not args.json:
        print(f"abrindo  : {diagnosis['url']}")
        print(f"vídeo    : {video}  ({video.stat().st_size / 1e6:.1f} MB)")
        if len(videos) > 1:
            print(f"outros   : {', '.join(path.name for path in videos[1:4])}")
        print("medindo…")

    payload = analyse_and_profile(video, destino / f"{video.stem}_analysis", settings,
                                 args.nome, Path(args.profile_dir))
    report = payload["report"]
    profile = payload["profile"]
    shots = report["shots"]["shot_count"]
    pacing = report["pacing"]
    result = {
        "video": str(video),
        "diagnosis": diagnosis,
        "analysis": {"shots": shots, "duration": report["media"]["duration"],
                     "cuts_per_second": pacing["cuts_per_second"],
                     "pacing_label": pacing["pacing_label"],
                     "bpm": (report.get("audio") or {}).get("bpm"),
                     "on_beat_ratio": (report.get("sync") or {}).get("on_beat_ratio"),
                     "colour": report["techniques"]["colour"]["labels"],
                     "transitions": _dominant_transition(report)},
        "profile": str(payload["profile_path"]),
        "signature": profile["signature"],
    }

    if args.music:
        sentence = (f"Faz uma edit do {args.personagem}" if args.personagem
                    else "Faz uma edit")
        sentence += " do mesmo jeito da referência"
        if args.frase:
            sentence += f" na parte do '{args.frase}'"
        duration = args.duracao or round(min(30.0, report["media"]["duration"] * 3), 1)
        flags = ["--plano"] if args.plano else []
        flags += ["--perfil", str(payload["profile_path"]),
                  "--ref", str(video),
                  "--musica", str(args.music), "--duracao", str(duration)]
        for source in args.sources:
            flags += ["--clipe", source]
        if args.frase:
            flags += ["--frase", args.frase]
        if args.musica_de:
            flags += ["--musica-de", str(args.musica_de)]
        if args.personagem:
            flags += ["--personagem", args.personagem]
        cmd = [sentence] + flags
        result["faz_command"] = "python scripts/faz.py " + " ".join(
            f'"{part}"' if (" " in part or "'" in part) else part for part in cmd)
        forwarded = cmd
        if args.workspace:
            forwarded = forwarded + ["--workspace", str(args.workspace)]
        if args.settings:
            forwarded = forwarded + ["--settings", str(args.settings)]
        if args.fazer:
            from scripts.faz import main as faz_main

            if not args.sources:
                from scripts.faz import DEFAULT_INBOX
                found = nlu.discover_inputs(DEFAULT_INBOX)
                if not found["sources"]:
                    print(f"para renderizar preciso dos clipes em {DEFAULT_INBOX} "
                          f"(ou --clipe)", file=sys.stderr)
                    return 4
            result["faz_exit"] = faz_main(forwarded)

    if args.json:
        print_json(result)
    else:
        print()
        print(f"shots    : {shots} em {report['media']['duration']:.1f}s "
              f"({pacing['cuts_per_second']} cuts/s, {pacing['pacing_label']})")
        print(f"câmera   : shake {report['techniques']['camera'].get('mean')} "
              f"(whips {report['techniques']['camera'].get('whip_shots')})")
        print(f"flashes  : {report['techniques']['flashes'].get('per_minute')}/min")
        print(f"cor      : {', '.join(report['techniques']['colour']['labels'])}")
        print(f"transição: {result['analysis']['transitions']}")
        if result["analysis"]["bpm"]:
            print(f"música   : {result['analysis']['bpm']} BPM na referência")
        print(f"perfil   : {payload['profile_path']}")
        for line in profile["signature"]:
            print(f"  · {line}")
        if result.get("faz_command"):
            print(f"\nreproduzir o estilo:\n  {result['faz_command']}")
    if result.get("faz_exit") not in (None, 0):
        return int(result["faz_exit"])
    return 0


if __name__ == "__main__":
    raise SystemExit(guard(lambda: main()))
