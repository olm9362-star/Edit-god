"""Natural-language brief parsing: one sentence in, structured request out."""

from __future__ import annotations

from pathlib import Path

import pytest

from core import nlu

ARTHUR = (
    'Faz uma Edit do Arthur Morgan com o John Marston com essa música e do mesmo '
    'jeito da Edit, mesma transições e etc, só que com o Arthur e o John Marston, '
    'na parte do "you my brother"'
)


def test_parses_the_real_request():
    brief = nlu.parse(ARTHUR)
    assert brief.subject == "Arthur Morgan"
    assert brief.partners == ["John Marston"], "the repeated first name is not a partner"
    assert brief.characters == ["Arthur Morgan", "John Marston"]
    assert brief.focus_phrase == "you my brother"
    assert brief.wants_style_match is True
    assert brief.wants_same_transitions is True
    assert brief.music_expected is True
    assert brief.duration is None, "the sentence never states a duration"


def test_duration_and_orientation():
    brief = nlu.parse("Cria uma edit do Gojo com o Sukuna, 15 segundos, vertical")
    assert brief.duration == 15.0
    assert brief.orientation == "vertical"
    assert nlu.parse("faz 20s do Kratos").duration == 20.0
    assert nlu.parse("edita 1.5 minutos do Kratos").duration == 90.0
    assert nlu.parse("faz um vídeo deitado do Kratos").orientation == "horizontal"


def test_names_survive_particles_and_verbs():
    assert nlu.parse("Faz uma edit do Arthur Morgan").characters == ["Arthur Morgan"]
    assert nlu.parse("Edita o Van Helsing com o Alucard").characters == \
        ["Van Helsing", "Alucard"]
    assert nlu.parse("faz uma edit épica do Kratos com 30s").characters == ["Kratos"]


def test_no_name_is_reported_not_invented():
    brief = nlu.parse("faz uma edit bem louca de 10 segundos")
    assert brief.subject is None
    assert any("no character name" in note for note in brief.notes)


def test_mode_intent():
    assert nlu.parse('faz do Arthur na parte do "you my brother" só o plano').mode == \
        "creator"
    assert nlu.parse("só analisa esse vídeo do Arthur").mode == "analyst"


def test_traits_come_from_words_only():
    assert "épico" in nlu.parse("faz uma edit épica do Kratos").traits()
    assert "dark" in nlu.parse("edit sombria e brutal do Toji").traits()
    assert nlu.parse("faz uma edit do Kratos").traits() == []


def test_quote_needs_delimiters():
    assert nlu.parse("faz do Arthur Morgan na parte do refrão").focus_phrase is None


def test_empty_request():
    brief = nlu.parse("   ")
    assert brief.subject is None
    assert "empty request" in brief.notes


def test_discover_inputs_by_name_and_extension(tmp_path: Path):
    inbox = tmp_path / "entrada"
    inbox.mkdir()
    (inbox / "referencia_edit.mp4").write_bytes(b"x")
    (inbox / "estilo_do_editor.mov").write_bytes(b"x")
    (inbox / "arthur_1.mp4").write_bytes(b"x")
    (inbox / "john_close.mkv").write_bytes(b"x")
    (inbox / "musica.mp3").write_bytes(b"x")
    (inbox / "track.wav").write_bytes(b"x")
    (inbox / "notes.txt").write_text("ignore me")

    found = nlu.discover_inputs(inbox)
    assert {path.name for path in found["references"]} == {"referencia_edit.mp4",
                                                           "estilo_do_editor.mov"}
    assert {path.name for path in found["sources"]} == {"arthur_1.mp4", "john_close.mkv"}
    assert {path.name for path in found["music"]} == {"musica.mp3", "track.wav"}


def test_discover_inputs_missing_folder(tmp_path: Path):
    found = nlu.discover_inputs(tmp_path / "nope")
    assert found == {"references": [], "sources": [], "music": []}


def test_brief_is_serialisable():
    payload = nlu.parse(ARTHUR).to_dict()
    assert payload["characters"] == ["Arthur Morgan", "John Marston"]
    assert payload["focus_phrase"] == "you my brother"


def test_square_orientation_is_understood():
    assert nlu.parse("faz um quadrado do Arthur Morgan").orientation == "square"
    assert nlu.parse("faz 1:1 do Kratos com o Atreus").orientation == "square"
    assert nlu.parse("faz um 1080x1080 do Gojo").orientation == "square"
