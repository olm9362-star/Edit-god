"""Natural-language briefs (pt-BR first) → structured edit request.

The point is that a creator should not have to learn 15 CLI flags. One sentence
like

    "Faz uma edit do Arthur Morgan com o John Marston, essa música, do mesmo
     jeito da referência, na parte do 'you my brother'"

is parsed into names, a quoted focus phrase, a style-match intent, a music
source, a target duration and an orientation. Anything the sentence does not
say stays ``None`` so the caller can fall back to a documented default instead
of inventing a value.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable

VIDEO_EXTENSIONS = {".mp4", ".mov", ".mkv", ".webm", ".m4v", ".avi", ".gif"}
AUDIO_EXTENSIONS = {".mp3", ".wav", ".m4a", ".aac", ".flac", ".ogg", ".opus"}

#: words that look like names when capitalised but are not subjects
STOP_NAMES = {
    "faz", "faça", "faca", "cria", "crie", "monte", "monta", "manda", "envia",
    "edita", "edite", "quero", "queria", "preciso", "usa", "use", "pega", "pega",
    "uma", "um", "uns", "umas", "o", "a", "os", "as", "do", "da", "dos", "das",
    "no", "na", "nos", "nas", "com", "sem", "para", "pra", "por", "que", "mas",
    "edit", "edição", "edicao", "video", "vídeo", "videos", "vídeos", "clipe",
    "clipes", "corte", "cortes", "mesmo", "mesma", "mesmos", "mesmas", "igual",
    "essa", "esse", "essas", "esses", "este", "esta", "aquele", "aquela",
    "eu", "você", "voce", "vc", "ele", "ela", "eles", "elas", "tudo", "nada",
    "só", "so", "não", "nao", "sim", "aqui", "ali", "depois", "antes", "tipo",
    "estilo", "referência", "referencia", "referencia:", "música", "musica",
    "som", "audio", "áudio", "beat", "trecho", "parte", "segundos", "minuto",
    "bot", "god", "edit-god", "editgod", "ele", "meu", "minha", "seu", "sua",
    "you", "my", "brother", "the", "like", "same", "style", "with", "and",
}

#: capitalised words that start a sentence in Portuguese
SENTENCE_STARTERS = {"faz", "faça", "faca", "cria", "crie", "monte", "monta",
                     "quero", "manda", "edita", "preciso", "gostaria"}

STYLE_PATTERNS = (
    r"mesm[oa]s?\s+(jeito|estilo|edi[çc][ãa]o|edit|transi[çc][õo]es|vibe|pegada)",
    r"do\s+mesmo\s+jeito", r"da\s+mesma\s+forma", r"igual\s+(a|ao|da|do)",
    r"no\s+estilo\s+d", r"same\s+style", r"like\s+the\s+edit", r"copi(a|ar)\s+o\s+estilo",
    r"no\s+jeito\s+d", r"estilo\s+da\s+edit",
)
TRANSITION_PATTERNS = (
    r"transi[çc][õo]es", r"transitions?", r"mesmas?\s+transi[çc][õo]es",
)
MUSIC_PATTERNS = (
    r"(essa|esta|a\s+mesma|com\s+essa|com\s+a)\s+(m[úu]sica|musica|song|som|track|beat|faixa)",
    r"com\s+(essa|esta)\s+m[úu]sica", r"with\s+this\s+(song|music|track)",
)
QUOTE_PATTERN = re.compile(r"[\"“”'«»]([^\"“”'«»]{2,80})[\"“”'«»]")
DURATION_PATTERN = re.compile(
    r"(\d{1,3}(?:[.,]\d{1,2})?)\s*(segundos?|secs?|s\b|minutos?|mins?|m\b)", re.IGNORECASE)
VERTICAL_PATTERN = re.compile(
    r"9\s*[:x]\s*16|vertical|reels?|shorts?|tiktok|stories|1080\s*[x×]\s*1920",
    re.IGNORECASE)
HORIZONTAL_PATTERN = re.compile(
    r"16\s*[:x]\s*9|horizontal|deitado|youtube\s+normal|1920\s*[x×]\s*1080",
    re.IGNORECASE)
SQUARE_PATTERN = re.compile(
    r"1\s*[:x]\s*1|quadrad[oa]|1080\s*[x×]\s*1080|feed\s+do\s+instagram",
    re.IGNORECASE)
PLAN_ONLY_PATTERN = re.compile(
    r"s[óo]\s+(o\s+)?plano|sem\s+render|n[ãa]o\s+renderiza|s[óo]\s+a?\s*timeline"
    r"|plan\s+only", re.IGNORECASE)
ANALYSE_ONLY_PATTERN = re.compile(
    r"s[óo]\s+analisa|apenas\s+analisa|s[óo]\s+an[áa]lise|analyse\s+only",
    re.IGNORECASE)

NAME_TOKEN = r"[A-ZÁÉÍÓÚÂÊÔÃÕÇ][a-záéíóúâêôãõç]+"
NAME_PATTERN = re.compile(
    rf"{NAME_TOKEN}(?:\s+(?:(?:d[aeo]s?|van|von|la|del|di)\s+)?{NAME_TOKEN})*")

#: connectors that can never start a name ("Edit do Arthur" → "Arthur")
LEAD_STRIP = {"de", "da", "do", "dos", "das", "com", "e", "que", "só", "so",
              "na", "no", "em", "essa", "esse", "esta", "este"}
#: …or end one, including nobiliary particles ("Van Helsing" keeps "Van")
TAIL_STRIP = LEAD_STRIP | {"van", "von", "la", "del", "di"}


@dataclass
class Brief:
    """What the sentence asked for. Unsaid things stay ``None``."""

    text: str = ""
    subject: str | None = None
    partners: list[str] = field(default_factory=list)
    focus_phrase: str | None = None
    duration: float | None = None
    wants_style_match: bool = False
    wants_same_transitions: bool = False
    music_expected: bool = False
    orientation: str | None = None          # "vertical" | "horizontal" | "square"
    mode: str | None = None                 # analyst | creator | godmode
    notes: list[str] = field(default_factory=list)

    @property
    def characters(self) -> list[str]:
        names = [self.subject] if self.subject else []
        return names + [name for name in self.partners if name != self.subject]

    def to_dict(self) -> dict[str, Any]:
        return {
            "text": self.text,
            "subject": self.subject,
            "partners": self.partners,
            "characters": self.characters,
            "focus_phrase": self.focus_phrase,
            "duration": self.duration,
            "wants_style_match": self.wants_style_match,
            "wants_same_transitions": self.wants_same_transitions,
            "music_expected": self.music_expected,
            "orientation": self.orientation,
            "mode": self.mode,
            "notes": self.notes,
        }

    def traits(self) -> list[str]:
        """Traits for the character engine, inferred only from the sentence."""
        traits: list[str] = []
        lowered = self.text.lower()
        table = {
            "épico": ("epic", "epic", "épi", "grandios"),
            "dark": ("dark", "sombri", "escur", "brutal", "violen"),
            "emocional": ("emocion", "triste", "sentimental", "chorei", "saudade"),
            "anime": ("anime", "manga", "mangá", "shonen"),
            "game": ("game", "jogo", "gameplay", "rdr2", "red dead", "gta"),
            "ação": ("ação", "acao", "action", "fight", "luta", "briga"),
            "velocidade": ("velocity", "rápid", "rapid", "speed", "acelerad"),
            "neon": ("neon", "cyber", "glitch"),
        }
        for trait, needles in table.items():
            if any(needle in lowered for needle in needles):
                traits.append(trait)
        return traits


def clean_names(candidates: Iterable[str], *, phrase: str | None = None) -> list[str]:
    """Filter capitalised chunks down to plausible character names."""
    phrase_text = (phrase or "").lower()
    names: list[str] = []
    for raw in candidates:
        name = re.sub(r"\s+", " ", raw).strip(" ,.;:!?")
        if not name:
            continue
        words = name.split()
        # leading verbs/connectors and trailing particles are never part of a name
        while words and words[0].lower() in STOP_NAMES | LEAD_STRIP:
            words.pop(0)
        while words and words[-1].lower() in STOP_NAMES | TAIL_STRIP:
            words.pop()
        name = " ".join(words)
        if not name:
            continue
        if name.lower() in phrase_text:
            continue
        first = name.split()[0]
        if first.lower() in STOP_NAMES and len(name.split()) == 1:
            continue
        if name.lower() in STOP_NAMES:
            continue
        if len(first) < 2:
            continue
        if name not in names:
            names.append(name)
    # "Arthur" next to "Arthur Morgan" is the same person, not a partner
    kept: list[str] = []
    for name in names:
        tokens = {token.lower() for token in name.split()}
        duplicate = any(
            tokens < {token.lower() for token in other.split()} for other in names
            if other != name)
        if not duplicate:
            kept.append(name)
    return kept


def parse(text: str) -> Brief:
    """Parse a free-text request into a :class:`Brief`."""
    brief = Brief(text=text.strip())
    if not brief.text:
        brief.notes.append("empty request")
        return brief

    quotes = [match.group(1).strip() for match in QUOTE_PATTERN.finditer(brief.text)]
    if quotes:
        brief.focus_phrase = max(quotes, key=len)

    # ---- names ------------------------------------------------------------- #
    spans: list[str] = []
    for match in NAME_PATTERN.finditer(brief.text):
        chunk = match.group(0)
        start = match.start()
        if start == 0 and chunk.split()[0].lower() in SENTENCE_STARTERS:
            # "Faz uma Edit do ..." — drop the leading verb, keep the rest
            rest = chunk.split()[1:]
            chunk = " ".join(rest)
            if not chunk:
                continue
        spans.append(chunk)
    names = clean_names(spans, phrase=brief.focus_phrase)
    if names:
        brief.subject = names[0]
        brief.partners = names[1:]
    else:
        brief.notes.append("no character name found — pass --personagem \"Nome\"")

    # ---- intent ------------------------------------------------------------ #
    lowered = brief.text.lower()
    brief.wants_style_match = any(re.search(pattern, lowered, re.IGNORECASE)
                                  for pattern in STYLE_PATTERNS)
    brief.wants_same_transitions = any(re.search(pattern, lowered, re.IGNORECASE)
                                       for pattern in TRANSITION_PATTERNS)
    brief.music_expected = any(re.search(pattern, lowered, re.IGNORECASE)
                               for pattern in MUSIC_PATTERNS)

    # ---- duration ---------------------------------------------------------- #
    match = DURATION_PATTERN.search(brief.text)
    if match:
        value = float(match.group(1).replace(",", "."))
        unit = match.group(2).lower()
        if "min" in unit or unit.startswith("m"):
            value *= 60.0
        brief.duration = round(value, 2)

    # ---- orientation + mode ------------------------------------------------ #
    if VERTICAL_PATTERN.search(brief.text):
        brief.orientation = "vertical"
    elif HORIZONTAL_PATTERN.search(brief.text):
        brief.orientation = "horizontal"
    elif SQUARE_PATTERN.search(brief.text):
        brief.orientation = "square"
    if PLAN_ONLY_PATTERN.search(brief.text):
        brief.mode = "creator"
    elif ANALYSE_ONLY_PATTERN.search(brief.text):
        brief.mode = "analyst"

    if brief.wants_style_match and not brief.wants_same_transitions:
        brief.notes.append("style match requested: transitions follow the measured reference")
    return brief


def discover_inputs(folder: str | Path) -> dict[str, list[Path]]:
    """Classify the media a user dropped into ``entrada/`` (or any folder).

    Names decide first (``referencia``/``ref``/``estilo`` vs
    ``musica``/``som``/``track``); extensions decide the rest. Nothing is
    guessed beyond that, and the caller always prints what it picked.
    """
    path = Path(folder)
    result: dict[str, list[Path]] = {"references": [], "sources": [], "music": []}
    if not path.exists():
        return result
    for file in sorted(path.rglob("*")):
        if not file.is_file():
            continue
        suffix = file.suffix.lower()
        name = file.stem.lower()
        if suffix in AUDIO_EXTENSIONS:
            result["music"].append(file)
            continue
        if suffix not in VIDEO_EXTENSIONS:
            continue
        if any(token in name for token in ("referencia", "referência", "reference",
                                           "ref", "estilo", "style", "original")):
            result["references"].append(file)
        else:
            result["sources"].append(file)
    return result
