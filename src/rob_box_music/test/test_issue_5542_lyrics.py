"""rob_box_project#5542: слова под нотами — из слогов партитуры слова словаря, и на каком они языке."""

from __future__ import annotations

import sqlite3
from dataclasses import replace

import pytest

from rob_box_music import lyrics as ly
from rob_box_music import material as mt
from rob_box_music import works as w
from rob_box_music.model import Key, PitchEvent


def test_syllables_become_words_with_their_places():
    verse = ((0, "1.Si", False), (2, "lent", True), (3, "night,", True), (4, "Ho", False), (6, "ly", True))
    assert ly.words_of(verse) == [("silent", (0, 2)), ("night", (3,)), ("holy", (4, 6))]


@pytest.mark.parametrize("text, word", [
    ("Heav’n", "heaven"), ("ev'ry", "every"), ("wand'ring", "wandering"), ("pow'r", "power"),
    ("don't", "don't"), ("I'll", "i'll"), ("that'll", "that'll"), ("o'er", "o'er"), ("'Round", "round"),
    ("Noël", "noel"), ("Ooooh!", "ooh"), ("Aaaah", "ah"), ("ba", "bah"), ("—", ""), ("...", ""),
])
def test_a_word_is_spelled_as_the_dictionary_has_it(text, word):
    assert ly.spelling(text) == word


@pytest.mark.parametrize("text, word", [
    ("Но", "но"), ("ночь,", "ночь"), ("в до", "вдо"), ("к.не", "кне"), ("нашъ,", "наш"), ("объятья", "объятья"),
    ("Bеликий", "великий"), ("Ра́до", "радо"), ("раассвете", "рассвете"), ("Владыыыка", "владыка"), ("ооой", "ой"),
    ("винооград", "винооград"), ("длиннее", "длиннее"), ("1.Тих", "тих"),
    # «ё» пишут не всегда
    ("Темная", "тёмная"), ("темно", "темно"), ("темница", "темница"), ("черный", "чёрный"), ("Ее", "её"),
    ("вечерний", "вечерний"), ("системный", "системный"), ("в.темную", "втёмную"), ("невеселый", "невесёлый"),
    ("звезды", "звёзды"), ("поет", "поёт"), ("все", "все"), ("зелёного", "зелёного"),
])
def test_a_russian_word_is_spelled_by_its_letters(text, word):
    assert ly.spelling(text) == word


@pytest.mark.parametrize("text, tongue", [
    ("Белый снег идёт и тает на крыльце", "ru"),
    ("ла ла ла ла", "ru"),
    ("Ой у лузі та ще й при березі", ""),  # украинский
    ("Ој што ми је мило", ""),  # сербский
    ("ябълко златна ябълко", ""),  # болгарский: «ъ» — гласная
    ("Снег идёт snow is falling", "en"),  # перевод вставлен в тот же куплет
])
def test_russian_is_seen_by_its_letters(text, tongue):
    assert ly.language([ly.spelling(word) for word in text.split()]) == tongue


@pytest.mark.parametrize("text, tongue", [
    ("silent night holy night all is calm all is bright", "en"),
    ("happy birthday to you happy birthday to you", "en"),
    ("stille nacht heilige nacht alles schläft einsam wacht", ""),
    ("ave maria gratia plena dominus tecum", ""),
    ("o bella ciao bella ciao bella ciao ciao ciao", ""),
    ("la la la la la", ""),
    ("", ""),
])
def test_english_is_seen_by_its_common_words(text, tongue):
    assert ly.language(text.split()) == tongue


def test_words_of_any_voice_and_any_verse_are_words_to_sing():
    """Слова хора часто стоят под альтом, а перевод — вторым куплетом."""
    silent, sung = replace(score().sung[0], name="part:1"), score("stille nacht", "silent night all is calm")
    assert ly.sung_language(replace(sung, sung=(silent, *sung.sung))) == "en"


def score(*verses) -> mt.ScoreMaterial:
    notes = tuple(PitchEvent(60 + at, float(at), 1.0, 2) for at in range(10))
    line = mt.SungPart("part:0", "Voice", notes, verses=tuple(
        tuple((at, word, True) for at, word in enumerate(verse.split())) for verse in verses))
    return mt.ScoreMaterial("pdmx:words", "Синтетика", "", "synthetic", "PD", (4, 4), 100, Key(0, "major"), notes,
                            sung=(line,))


def test_the_index_knows_which_scores_have_words_to_sing():
    """Хор ищет песню со словами по индексу: читать все ноты каталога ради этого нельзя."""
    rows = [replace(w.score_index_row(material, bars=3, file=f"{at}.json"), material_id=f"pdmx:{at}")
            for at, material in enumerate((score("silent night holy night", "round yon virgin"), score("stille nacht"),
                                           score(), replace(score(), sung=()), score("белый снег идёт")))]
    conn = sqlite3.connect(":memory:")
    w.write_score_index(conn, rows)
    assert conn.execute("SELECT material_id, words FROM score_index ORDER BY material_id").fetchall() == [
        ("pdmx:0", "en"), ("pdmx:1", ""), ("pdmx:2", ""), ("pdmx:3", ""), ("pdmx:4", "ru")]
