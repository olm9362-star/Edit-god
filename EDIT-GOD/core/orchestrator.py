"""Orchestrator: the session that walks the eleven-stage EDIT GOD flow.

The flow is explicit and resumable.  Every stage writes artifacts into the
session folder and updates ``session.json``; a later call (or another machine)
can pick up exactly where it stopped.  ``run`` executes as many stages as the
available inputs allow and reports precisely what is missing instead of
pretending a stage happened.

Stages
------
1. reference      analyse reference video(s)
2. character      who/what the edit is about
3. discovery      favourite editors → creator DNA
4. research       trends + music candidates (sourced entries only)
5. music          measure/rank the music
6. concept        creative plan (the Edit Director's decision document)
7. timeline       executable timeline
8. render         real MP4
9. quality        measurements + score + fixes
10. revise        apply fixes, re-render, re-check
11. deliver       final package + human-readable report
"""

from __future__ import annotations

import json
import shutil
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Sequence

from . import (analysis, audio, character as character_mod, creative_engine,
               memory as memory_mod, music as music_mod, pool as pool_mod,
               quality_control, render as render_mod, research as research_mod,
               style_profile, timeline as timeline_mod, virality)
from .ffmpeg import FFmpeg
from .paths import PROFILES_DIR, SKILL_ROOT, rel_to_repo, session_dir, session_id, workspace_dir

STAGES = ("reference", "character", "discovery", "research", "music", "concept",
          "timeline", "render", "quality", "revise", "deliver")
MODES = ("analyst", "creator", "godmode", "experimental")
CREATORS_DIR = PROFILES_DIR / "creators"
CHARACTERS_DIR = PROFILES_DIR / "characters"


@dataclass
class Stage:
    name: str
    status: str = "pending"          # pending | done | skipped | blocked | failed
    detail: str = ""
    artifacts: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {"name": self.name, "status": self.status, "detail": self.detail,
                "artifacts": self.artifacts}


class Session:
    """One edit project, persisted as JSON."""

    def __init__(self, workspace: str | Path | None = None, label: str | None = None,
                 mode: str = "creator", settings: dict[str, Any] | None = None,
                 session: str | None = None):
        self.settings = settings or {}
        self.workspace = workspace_dir(
            workspace, (self.settings or {}).get("workspace_root"))
        self.id = session or session_id(label)
        self.dir = session_dir(self.workspace, self.id)
        self.artifacts_dir = self.dir / "artifacts"
        self.artifacts_dir.mkdir(parents=True, exist_ok=True)
        self.state_path = self.dir / "session.json"
        if mode not in MODES:
            raise ValueError(f"mode must be one of {', '.join(MODES)} — got '{mode}'")
        self.mode = mode
        self.stages: dict[str, Stage] = {name: Stage(name) for name in STAGES}
        self.inputs: dict[str, Any] = {
            "references": [], "sources": [], "music": [], "character": None,
            "profiles": [], "trends": [],
        }
        self.results: dict[str, Any] = {}
        self.log: list[dict[str, Any]] = []
        self.memory = memory_mod.Memory(self.workspace / "memory" / "memory.json")
        self.ledger = research_mod.Ledger(self.dir / "research" / "ledger.json")
        self._reference_report: dict[str, Any] | None = None
        self._timeline: timeline_mod.Timeline | None = None
        self._pool: list[timeline_mod.ShotSource] = []
        self._plan: dict[str, Any] | None = None
        self._music_analysis: dict[str, Any] | None = None
        self._render: dict[str, Any] | None = None
        self._qc: dict[str, Any] | None = None
        self._virality: dict[str, Any] | None = None

    # -- persistence -------------------------------------------------------- #
    def to_dict(self) -> dict[str, Any]:
        return {
            "schema": "editgod.session.v1",
            "id": self.id,
            "mode": self.mode,
            "workspace": str(self.workspace),
            "stages": {name: stage.to_dict() for name, stage in self.stages.items()},
            "inputs": self.inputs,
            "results": self.results,
            "log": self.log[-100:],
        }

    def save(self) -> Path:
        self.state_path.write_text(json.dumps(self.to_dict(), indent=2, ensure_ascii=False),
                                   encoding="utf-8")
        return self.state_path

    @staticmethod
    def load(path: str | Path, settings: dict[str, Any] | None = None) -> "Session":
        state = json.loads(Path(path).read_text(encoding="utf-8"))
        session = Session(workspace=Path(state["workspace"]), session=state["id"],
                          mode=state.get("mode", "creator"), settings=settings)
        for name, data in (state.get("stages") or {}).items():
            if name in session.stages:
                session.stages[name] = Stage(**data)
        session.inputs.update(state.get("inputs") or {})
        session.results.update(state.get("results") or {})
        session.log = list(state.get("log") or [])
        return session

    # -- helpers ------------------------------------------------------------ #
    def _note(self, stage: str, status: str, detail: str,
              artifacts: Sequence[str] | None = None) -> None:
        entry = self.stages[stage]
        entry.status = status
        entry.detail = detail
        if artifacts:
            entry.artifacts = [rel_to_repo(Path(a)) if Path(str(a)).exists() else str(a)
                               for a in artifacts]
        self.log.append({"stage": stage, "status": status, "detail": detail})
        self.save()

    def stage_report(self) -> str:
        lines = [f"Session {self.id} — mode {self.mode}"]
        for name in STAGES:
            stage = self.stages[name]
            marker = {"done": "✓", "skipped": "-", "blocked": "!", "failed": "✗",
                      "pending": "·"}.get(stage.status, "?")
            lines.append(f"  {marker} {name:<11} {stage.status:<8} {stage.detail[:90]}")
        return "\n".join(lines)

    def _stage_artifact(self, name: str) -> Path:
        path = self.artifacts_dir / name
        path.mkdir(parents=True, exist_ok=True)
        return path

    # --- stage 1: reference ------------------------------------------------ #
    def analyze_reference(self, paths: Sequence[str | Path] | None = None,
                          quick: bool = False) -> dict[str, Any]:
        targets = [Path(p) for p in (paths or self.inputs.get("references", []))]
        if not targets:
            self._note("reference", "skipped", "no reference video supplied")
            return {}
        reports: list[dict[str, Any]] = []
        out_root = self._stage_artifact("reference")
        ff = FFmpeg()
        for index, target in enumerate(targets):
            if not target.exists():
                self._note("reference", "failed", f"reference not found: {target}")
                return {}
            options = analysis.AnalysisOptions()
            if quick:
                options = analysis.AnalysisOptions(sample_width=64, sample_fps=6.0,
                                                   max_keyframes=8,
                                                   keyframe_width=320, with_audio=True)
            report = analysis.analyze(target, out_root / f"{index}_{target.stem}", options,
                                     settings=self.settings)
            reports.append(report)
            self.inputs.setdefault("references", [])
            if str(target) not in self.inputs["references"]:
                self.inputs["references"].append(str(target))
            # promote to a creator DNA profile so later stages can reuse it
            profile = style_profile.from_analysis(
                report, name=f"{target.stem} (measured)",
                creator=target.stem, mode="measured")
            saved = style_profile.save(profile, self._stage_artifact("reference") / "profiles")
            self.inputs.setdefault("profiles", [])
            if saved.stem not in [Path(p).stem for p in self.inputs["profiles"]]:
                self.inputs["profiles"].append(str(saved))
            if not self.stages["discovery"].artifacts:
                self._note("discovery", "done",
                           f"style profile measured from {target.name} "
                           f"({', '.join(profile.get('signature', [])[:2])})",
                           [str(saved)])
        self._reference_report = reports[0] if reports else None
        self.results["reference"] = {
            "count": len(reports),
            "duration": reports[0].get("sampling", {}).get("duration"),
            "shots": reports[0].get("shots", {}).get("shot_count"),
            "bpm": (reports[0].get("audio") or {}).get("bpm"),
            "limitations": reports[0].get("limitations", []),
        }
        self._note("reference", "done",
                   f"analysed {len(reports)} reference(s); "
                   f"{self.results['reference'].get('shots')} shots, "
                   f"bpm {self.results['reference'].get('bpm')}",
                   [str(self._stage_artifact("reference"))])
        return self.results["reference"]

    # --- stage 2: character ------------------------------------------------ #
    def set_character(self, brief: dict[str, Any] | str) -> dict[str, Any]:
        if isinstance(brief, str):
            brief = {"name": brief}
        profile = character_mod.from_brief(brief)
        self.inputs["character"] = profile.to_dict()
        saved = character_mod.save(profile, self._stage_artifact("character"))
        self._note("character", "done",
                   f"{profile.name}: traits {profile.traits or '—'}, grade {profile.grade}, "
                   f"confidence {profile.confidence}", [str(saved)])
        return profile.to_dict()

    # --- stage 3: creator discovery ---------------------------------------- #
    def add_creator_profile(self, profile: dict[str, Any] | str | Path) -> dict[str, Any]:
        if isinstance(profile, (str, Path)):
            path = Path(profile)
            data = style_profile.load(path) if path.exists() else None
            if data is None:
                found = style_profile.find(CREATORS_DIR, str(profile))
                if found is None:
                    raise FileNotFoundError(
                        f"no creator profile for '{profile}' — analyse a reference video or "
                        f"provide a profile file")
                data = found
        else:
            data = dict(profile)
        issues = style_profile.validate(data)
        if issues:
            raise ValueError("invalid creator profile: " + "; ".join(issues))
        saved = style_profile.save(data, self._stage_artifact("discovery"))
        self.inputs.setdefault("profiles", [])
        if str(saved) not in self.inputs["profiles"]:
            self.inputs["profiles"].append(str(saved))
        if data.get("creator"):
            self.memory.favourite_creator(str(data["creator"]), data.get("id"))
            self.memory.save()
        self._note("discovery", "done",
                   f"profile '{data.get('name')}' verified={data.get('verified')} "
                   f"signature: {'; '.join(data.get('signature', [])[:3])}", [str(saved)])
        return data

    # --- stage 4: research ------------------------------------------------- #
    def add_research(self, items: Sequence[dict[str, Any]] | None = None,
                     from_file: str | Path | None = None) -> dict[str, Any]:
        added = []
        rejected: list[dict[str, Any]] = []
        if from_file:
            payload = json.loads(Path(from_file).read_text(encoding="utf-8"))
            items = payload.get("findings", payload) if isinstance(payload, dict) else payload
        for item in items or []:
            try:
                added.append(self.ledger.add(item).to_dict())
            except research_mod.ResearchError as exc:
                title = (item or {}).get("title") if isinstance(item, dict) else None
                rejected.append({"title": title, "reason": str(exc)})
                self.log.append({"stage": "research", "status": "rejected",
                                 "detail": str(exc)})
        self.ledger.save()
        md = self.dir / "research" / "ledger.md"
        md.parent.mkdir(parents=True, exist_ok=True)
        md.write_text(self.ledger.to_markdown(), encoding="utf-8")
        summary = self.ledger.summary()
        self.results["research"] = summary
        status = "done" if self.ledger.findings else "skipped"
        self._note("research", status,
                   f"{summary['total']} sourced findings ({summary['fresh']} fresh, "
                   f"{summary['verified']} verified)", [str(md)])
        self.inputs["trends"] = [f.to_dict() for f in self.ledger.findings]
        # rejections are part of the result: a finding without a source is not data
        return {**summary, "accepted": added, "rejected": rejected}

    # --- stage 5: music ---------------------------------------------------- #
    def select_music(self, files: Sequence[str | Path] | None = None,
                     external: Sequence[dict[str, Any]] | None = None
                     ) -> dict[str, Any]:
        files = list(files or self.inputs.get("music", []))
        candidates: list[music_mod.Candidate] = []
        if files:
            candidates.extend(music_mod.analyse_local(files, self.settings))
        for item in external or []:
            candidates.append(music_mod.external_candidate(
                title=str(item.get("title", "untitled")),
                artist=item.get("artist"), url=item.get("url"), source=item.get("source"),
                licence=str(item.get("licence", "unknown")), bpm=item.get("bpm"),
                note=str(item.get("note", ""))))
        if not candidates and self.inputs.get("references"):
            # fall back to the reference's own audio for tempo/structure only
            self._note("music", "skipped",
                       "no music supplied; using the reference's tempo grid for timing")
            return {}
        duration = float(self.results.get("reference", {}).get("duration") or 18.0)
        ranked = music_mod.rank(candidates, target_duration=duration)
        usable = [c for c in ranked if c.usable]
        rejected = [c for c in ranked if not c.usable]
        self.music_candidates = usable
        if not usable:
            # nothing to play: say so instead of recommending a broken path
            reasons = "; ".join(f"{c.title}: {c.warnings[0] if c.warnings else 'unusable'}"
                                for c in rejected) or "no music supplied"
            self._music_analysis = None
            detail = f"no usable music file ({reasons}) — timeline falls back to the beat grid"
            self._note("music", "blocked", detail)
            payload = {"candidates": [c.to_dict() for c in ranked], "recommended": None,
                       "rejected": [c.to_dict() for c in rejected],
                       "analysis": None, "notes": music_mod.platform_notes(),
                       "detail": detail}
            path = self._stage_artifact("music") / "music_selection.json"
            path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
            self.results["music"] = payload
            return payload
        played = [c for c in usable if c.path]
        if played:
            try:
                self._music_analysis = audio.analyse(FFmpeg(), played[0].path)
            except Exception as exc:
                self.log.append({"stage": "music", "status": "warning",
                                 "detail": f"audio analysis failed: {exc}"})
        payload = {
            "candidates": [c.to_dict() for c in ranked],
            "recommended": usable[0].to_dict() if usable else None,
            "rejected": [c.to_dict() for c in rejected],
            "analysis": {
                "bpm": (self._music_analysis or {}).get("bpm"),
                "beats": len((self._music_analysis or {}).get("beats", [])),
                "drops": (self._music_analysis or {}).get("drops", []),
                "duration": (self._music_analysis or {}).get("duration"),
            } if self._music_analysis else None,
            "notes": music_mod.platform_notes(),
        }
        path = self._stage_artifact("music") / "music_selection.json"
        path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
        self.results["music"] = payload
        note = (f"{len(usable)} usable candidate(s); pick: {usable[0].title} "
                f"(score {usable[0].score})")
        if rejected:
            note += f"; {len(rejected)} rejected"
        self._note("music", "done", note, [str(path)])
        return payload

    # --- stage 6: concept -------------------------------------------------- #
    def compose_concept(self, overrides: dict[str, Any] | None = None) -> dict[str, Any]:
        brief = dict(overrides or {})
        if self.inputs.get("character"):
            brief.setdefault("character", self.inputs["character"]["name"])
        profiles = []
        for entry in self.inputs.get("profiles", []):
            try:
                profiles.append(style_profile.load(entry))
            except (OSError, json.JSONDecodeError):
                continue
        character = None
        if self.inputs.get("character"):
            character = character_mod.Character.from_dict(self.inputs["character"])
        if brief.get("traits") and character is not None:
            character = character_mod.from_brief({
                "name": character.name, "traits": brief["traits"],
                "brief": character.brief, "facts": character.facts,
            })
        reference = self._reference_report or {}
        plan = creative_engine.compose(
            brief=brief, character=character, profiles=profiles, memory=self.memory,
            music_candidates=getattr(self, "music_candidates", []) or None,
            music_analysis=self._music_analysis or (reference.get("audio") or None),
            research=self.ledger.summary(),
            session_seed=f"{self.id}:{brief.get('title', '')}",
        )
        json_path, md_path = creative_engine.save_plan(plan, str(self._stage_artifact("concept")))
        self._plan = plan
        self.results["concept"] = {"title": plan["title"], "concept": plan["concept"],
                                   "risks": plan["risks"]}
        self._note("concept", "done", plan["concept"][:140], [json_path, md_path])
        return plan

    # --- stage 7: timeline ------------------------------------------------- #
    def build_sources(self, sources: Sequence[str | Path] | None = None,
                      split_shots: bool = False) -> str:
        paths = [Path(p) for p in (sources or self.inputs.get("sources", []))]
        if not paths:
            raise ValueError("no source footage supplied")
        if split_shots:
            pool: list[timeline_mod.ShotSource] = []
            for path in paths:
                pool.extend(pool_mod.from_video_shots(path))
        else:
            pool = pool_mod.from_files(paths)
        if not pool:
            raise ValueError("source footage produced an empty pool")
        self._pool = pool
        self.inputs["sources"] = [str(p) for p in paths]
        data = pool_mod.to_dict(pool)
        path = self._stage_artifact("timeline") / "source_pool.json"
        path.write_text(json.dumps(data, indent=2), encoding="utf-8")
        self.log.append({"stage": "timeline", "status": "info",
                         "detail": f"pool: {pool_mod.describe(pool)}"})
        self.save()
        return str(path)

    def build_timeline(self, overrides: dict[str, Any] | None = None) -> timeline_mod.Timeline:
        if not self._pool:
            self.build_sources()
        plan = self._plan or self.compose_concept()
        direction = dict(plan.get("direction") or {})
        direction["text"] = plan.get("direction", {}).get("text") or plan.get("text") or []
        direction.update(overrides or {})
        music = self._music_analysis or {}
        music = dict(music)
        if self._music_analysis:
            music["path"] = (getattr(self, "music_candidates", []) or [None])[0]
            music["path"] = music["path"].path if music["path"] else None
            offset = float(direction.get("music_offset") or 0.0)
            music["offset"] = offset
            if offset > 0 and music.get("path") and Path(music["path"]).exists():
                # the cut must hear what the render will hear: re-measure the window
                window_seconds = float(direction.get("duration") or music.get("duration")
                                       or 18.0)
                try:
                    from core import audio as audio_mod

                    wav = (self._stage_artifact("music")
                           / f"window_{offset:08.2f}.wav")
                    audio_mod.decode_to_wav(FFmpeg(), music["path"], wav,
                                            start=offset,
                                            duration=max(2.0, window_seconds))
                    window = dict(audio_mod.analyse(FFmpeg(), wav))
                    measured = float(window.get("duration") or 0.0)
                    if measured < min(1.0, window_seconds * 0.5):
                        raise RuntimeError(
                            f"only {measured:.2f}s of audio exists at {offset:g}s")
                    window["path"] = music["path"]
                    window["offset"] = offset
                    window["window_start"] = offset
                    music = window
                    self._music_analysis = window   # QC and retime use the same grid
                    self.log.append({"stage": "music", "status": "info",
                                     "detail": f"beat grid measured on {offset:g}s–"
                                               f"{offset + measured:g}s window"})
                except Exception as exc:
                    # never keep an offset the beat grid does not describe
                    music = dict(self._music_analysis or {})
                    music["path"] = (getattr(self, "music_candidates", []) or [None])[0]
                    music["path"] = music["path"].path if music["path"] else None
                    music["offset"] = 0.0
                    self.log.append({"stage": "music", "status": "warning",
                                     "detail": f"music offset {offset:g}s could not be "
                                               f"measured ({type(exc).__name__}: {exc}); "
                                               f"using the whole track from 0s"})
        elif self.results.get("reference", {}).get("bpm"):
            music = {"bpm": self.results["reference"]["bpm"], "duration": direction.get(
                "duration") or self.results.get("reference", {}).get("duration")}
        else:
            music = {"bpm": 120.0, "duration": direction.get("duration") or 18.0}
        context = {
            "sources": pool_mod.to_dict(self._pool),
            "music": music,
            "style": {},
            "direction": direction,
            "settings": self.settings,
            "target_duration": direction.get("duration"),
            "title": plan.get("title"),
        }
        timeline = timeline_mod.build(context)
        problems = timeline.validate()
        if problems:
            self._note("timeline", "failed", "; ".join(problems[:3]),
                       [str(self.dir)])
            raise ValueError("timeline validation failed: " + "; ".join(problems))
        path = timeline.save(self._stage_artifact("timeline") / "timeline.json")
        md = self._stage_artifact("timeline") / "timeline.md"
        md.write_text("```\n" + timeline.describe() + "\n```\n", encoding="utf-8")
        self._timeline = timeline
        self.results["timeline"] = {
            "segments": len(timeline.segments),
            "duration": timeline.total_duration,
            "cuts": timeline.cut_times,
        }
        self._note("timeline", "done",
                   f"{len(timeline.segments)} segments / "
                   f"{timeline.total_duration:.2f}s", [str(path), str(md)])
        return timeline

    # --- stage 8: render --------------------------------------------------- #
    def render(self, out_name: str = "final.mp4", keep_intermediates: bool = False,
               progress: Callable[[str, float], None] | None = None) -> dict[str, Any]:
        timeline = self._timeline or self.build_timeline()
        out_dir = self.dir / "render"
        out_dir.mkdir(parents=True, exist_ok=True)
        music_path = (timeline.music or {}).get("path")
        assets = {seg.source: seg.source for seg in timeline.segments}
        result = render_mod.render(
            timeline, out_dir / out_name, self.dir / "render_work",
            assets=assets, music=music_path, progress=progress,
            keep_intermediates=keep_intermediates,
        )
        self._render = result.to_dict()
        self.results["render"] = self._render
        self._note("render", "done",
                   f"{result.duration}s, {result.segments} segments, "
                   f"{result.blocks} transition blocks", [result.output])
        return self._render

    # --- stage 9: quality -------------------------------------------------- #
    def quality(self) -> dict[str, Any]:
        if not self._render:
            raise RuntimeError("render first")
        timeline = self._timeline
        assert timeline is not None
        beats = (self._music_analysis or {}).get("beats", [])
        report = quality_control.inspect(self._render["output"], timeline,
                                         settings=self.settings, beats=beats)
        json_path, md_path = quality_control.write_report(
            report, self._stage_artifact("quality"))
        self._qc = report
        self.results["quality"] = {"score": report["score"], "grade": report["grade"],
                                   "fixes": [f["action"] for f in report["fixes"]]}
        self._note("quality", "done",
                   f"score {report['score']} ({report['grade']}), "
                   f"{len(report['fixes'])} fix(es) proposed", [str(json_path), str(md_path)])
        if self._timeline:
            self._virality = virality.evaluate(self._timeline, beats=beats,
                                              research_fresh=self.ledger.summary()["fresh"])
            vpath = self._stage_artifact("quality") / "virality.md"
            vpath.write_text(virality.render_markdown(self._virality), encoding="utf-8")
            self.results["virality"] = {"overall": self._virality["overall"]}
        return report

    # --- stage 10: revise -------------------------------------------------- #
    def revise(self, max_rounds: int | None = None,
               progress: Callable[[str, float], None] | None = None) -> dict[str, Any]:
        qc_settings = (self.settings or {}).get("quality", {})
        rounds = int(max_rounds if max_rounds is not None else qc_settings.get("max_retries", 2))
        min_score = float(qc_settings.get("min_score_to_ship", 72))
        applied: list[str] = []
        timeline = self._timeline
        assert timeline is not None
        report = self._qc or self.quality()
        for _ in range(max(0, rounds)):
            if report["score"] >= min_score and not report.get("blocking_errors"):
                break
            changed = False
            for fix in report.get("fixes", []):
                action = fix["action"]
                params = fix.get("params") or {}
                if action == "cap_flash":
                    removed = timeline_mod.cap_flash_rate(
                        timeline, float(params.get("max_per_second", 3.0)))
                    changed = changed or removed > 0
                    applied.append(f"cap_flash removed {removed} flash accent(s)")
                elif action == "retime_to_beats":
                    beats = [b["time"] for b in (self._music_analysis or {}).get("beats", [])]
                    moved = timeline_mod.retime_to_beats(
                        timeline, beats, float(params.get("tolerance", 0.08)))
                    changed = changed or moved > 0
                    applied.append(f"retime_to_beats moved {moved} cut(s)")
                elif action == "remove_effect":
                    removed = timeline_mod.remove_effect(timeline, params.get("effect", ""))
                    changed = changed or removed > 0
                    applied.append(f"remove_effect {params.get('effect')}: {removed}")
                elif action == "set_grade":
                    timeline_mod.set_grade(timeline, params.get("grade", "cinematic"),
                                           float(params.get("strength", 0.6)))
                    changed = True
                    applied.append(f"set_grade {params.get('grade')}")
                elif action == "adjust_loudness":
                    timeline.render["audio_policy"] = "compress"
                    changed = True
                    applied.append("adjust_loudness: enable compression before loudnorm")
            if not changed:
                applied.append("no automatic fix left — needs a creative decision")
                break
            timeline.save(self._stage_artifact("timeline") / "timeline.json")
            self.render(progress=progress)
            report = self.quality()
        if applied:
            detail = f"{len(applied)} action(s): " + "; ".join(applied[:4])
            status = "done"
        elif report.get("fixes"):
            issues = sorted({fix["issue"] for fix in report["fixes"]})
            detail = (f"score {report['score']} is above the ship threshold "
                      f"({min_score}): {len(report['fixes'])} proposed fix(es) left "
                      f"unapplied ({'; '.join(issues[:3])})")
            status = "skipped"
        else:
            detail = "no fixes were proposed"
            status = "skipped"
        self._note("revise", status, detail, [str(self._stage_artifact("quality"))])
        return {"applied": applied, "score": report["score"], "grade": report["grade"]}

    # --- stage 11: deliver ------------------------------------------------- #
    def deliver(self) -> dict[str, Any]:
        if not self._render and not self._timeline:
            raise RuntimeError("nothing has been produced yet")
        out = self._stage_artifact("deliver")
        report_path = out / "EDIT_GOD_REPORT.md"
        self.stages["deliver"].status = "done"
        self.stages["deliver"].detail = "final package written"
        lines: list[str] = []
        add = lines.append
        add(f"# {self._plan['title'] if self._plan else 'EDIT GOD edit'}")
        add("")
        add(f"- Session: `{self.id}` — mode `{self.mode}`")
        if self._render:
            add(f"- Video: `{rel_to_repo(Path(self._render['output']))}`")
            add(f"- Duration: {self._render['duration']}s · "
                f"{self._timeline.project.get('width')}x"
                f"{self._timeline.project.get('height')} · "
                f"{self._timeline.project.get('fps')} fps")
        elif self._timeline:
            add("- No render in this mode; the executable timeline is the deliverable.")
        if self._qc:
            add(f"- Quality score: **{self._qc['score']}/100** ({self._qc['grade']})")
        if self._virality:
            add(f"- Virality structure: {self._virality['overall']}/100 "
                f"(structural review, not a reach forecast)")
        add("")
        add("## Stage results")
        add("")
        for name in STAGES:
            stage = self.stages[name]
            add(f"- **{name}** — {stage.status}: {stage.detail}")
        if self._plan:
            add("")
            add("## Concept")
            add("")
            add(self._plan["concept"])
            add("")
            add("## Risks and limitations")
            add("")
            for risk in self._plan.get("risks", []):
                add(f"- {risk}")
        if self._qc and self._qc.get("fixes"):
            add("")
            add("## Open fixes")
            for fix in self._qc["fixes"]:
                add(f"- {fix['issue']} → `{fix['action']}`")
        if self._virality:
            add("")
            add("## Structural recommendations")
            for tip in self._virality["recommendations"]:
                add(f"- {tip}")
        add("")
        add("## Files")
        for name in STAGES:
            for artifact in self.stages[name].artifacts:
                add(f"- `{artifact}`")
        report_path.write_text("\n".join(lines), encoding="utf-8")
        artifacts = [str(report_path)]
        if self._render:
            artifacts.append(self._render["output"])
        self._note("deliver", "done", "final package written", artifacts)
        return {"report": str(report_path),
                "video": (self._render or {}).get("output"),
                "timeline": str(self._stage_artifact("timeline") / "timeline.json")
                if self._timeline else None,
                "session": str(self.state_path)}

    # --- full run ---------------------------------------------------------- #
    MEDIA_OVERRIDE_KEYS = ("width", "height", "fps", "crf", "preset", "pix_fmt",
                           "video_codec", "audio_codec", "audio_bitrate",
                           "audio_sample_rate")

    def _apply_media_overrides(self, overrides: dict[str, Any]) -> dict[str, Any]:
        """Split delivery-format keys out of the creative overrides.

        ``--override width=1080`` has to reach ``settings['media']`` because that
        is what the timeline builder reads; everything else is creative direction.
        """
        media = dict(self.settings.get("media") or {})
        applied: dict[str, Any] = {}
        for key in self.MEDIA_OVERRIDE_KEYS:
            if key in overrides:
                media[key] = overrides.pop(key)
                applied[key] = media[key]
        if applied:
            self.settings = {**self.settings, "media": media}
        return applied

    def run(self, references: Sequence[str | Path] | None = None,
            sources: Sequence[str | Path] | None = None,
            music: Sequence[str | Path] | None = None,
            character_brief: dict[str, Any] | str | None = None,
            profiles: Sequence[Any] | None = None,
            overrides: dict[str, Any] | None = None,
            split_shots: bool = False, revise: bool = True,
            progress: Callable[[str, float], None] | None = None) -> dict[str, Any]:
        """Execute as far as the supplied inputs allow, honestly."""
        result: dict[str, Any] = {"session": self.id, "stages": {}}
        overrides = dict(overrides or {})
        media_applied = self._apply_media_overrides(overrides)
        try:
            if references:
                self.analyze_reference(references)
            else:
                self._note("reference", "skipped", "no reference supplied")
            if character_brief:
                self.set_character(character_brief)
            else:
                self._note("character", "blocked",
                           "needs a character/topic brief (name + traits)")
            for profile in profiles or []:
                self.add_creator_profile(profile)
            if not self.stages["discovery"].artifacts:
                self._note("discovery", "skipped",
                           "no editor profile supplied yet — analyse a reference video or "
                           "add a creator DNA file to unlock style matching")
            if not self.stages["research"].artifacts:
                self._note("research", "skipped",
                           "no sourced trend/music findings recorded (see "
                           "modules/trend_hunter.md)")
            if music:
                self.inputs["music"] = [str(m) for m in music]
            self.select_music()
            self.compose_concept(overrides)

            if self.mode == "analyst":
                self._note("timeline", "skipped", "analyst mode stops after the research report")
                result["stages"] = {n: st.status for n, st in self.stages.items()}
                self.save()
                return result

            if sources:
                self.build_sources(sources, split_shots=split_shots)
            else:
                self._note("timeline", "blocked", "needs source footage to cut")
                result["stages"] = {n: st.status for n, st in self.stages.items()}
                self.save()
                return result
            self.build_timeline(overrides)
            if self.mode == "creator":
                self._note("render", "skipped",
                           "creator mode delivers the plan + executable timeline "
                           "(use --mode godmode to render)")
                self.deliver()
                result["stages"] = {n: st.status for n, st in self.stages.items()}
                result["results"] = self.results
                self.save()
                return result

            self.render(progress=progress)
            self.quality()
            if revise:
                self.revise(progress=progress)
            self.deliver()
        except Exception as exc:  # surface the failure instead of faking success
            current = next((s for s in STAGES if self.stages[s].status == "pending"), "render")
            self._note(current, "failed", f"{type(exc).__name__}: {exc}")
            result["error"] = f"{type(exc).__name__}: {exc}"
        result["stages"] = {n: s.status for n, s in self.stages.items()}
        result["results"] = self.results
        self.save()
        return result


def find_session(workspace: str | Path, session_id_value: str) -> Path:
    base = Path(workspace) / "sessions" / session_id_value
    path = base / "session.json"
    if not path.exists():
        raise FileNotFoundError(f"session not found: {session_id_value}")
    return path


def list_sessions(workspace: str | Path) -> list[dict[str, Any]]:
    base = Path(workspace) / "sessions"
    if not base.exists():
        return []
    out = []
    for folder in sorted(base.iterdir(), reverse=True):
        state = folder / "session.json"
        if not state.exists():
            continue
        try:
            data = json.loads(state.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            continue
        out.append({"id": data.get("id"), "mode": data.get("mode"),
                    "stages": {k: v.get("status") for k, v in
                               (data.get("stages") or {}).items()}})
    return out


def clean_session(workspace: str | Path, session_id_value: str,
                  keep_report: bool = True) -> None:
    folder = Path(workspace) / "sessions" / session_id_value
    if not folder.exists():
        return
    if keep_report:
        deliver = folder / "artifacts" / "deliver"
        if deliver.exists():
            for item in ("EDIT_GOD_REPORT.md",):
                src = deliver / item
                if src.exists():
                    shutil.copy2(src, folder / item)
    shutil.rmtree(folder / "render_work", ignore_errors=True)
