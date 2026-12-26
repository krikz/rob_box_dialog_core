"""Песня начинается с темы и её затакта (rob_box_project#3609): «Калинка» — с «Ка-», «К Элизе» — с «ми — ре диез».

Затакт к первому такту партитура хранит отдельно (``ScoreMaterial.pickup``, 0.7.263), и песня его не играла. Тему
посреди пьесы песня начинала с тактовой черты: перед затактом звучал хвост прошлой фразы (проба 316 заказов: у трети
пьес, где тема известна).

Проверяется то, что услышит scsynth (``test_issue_3609_song_meter.heard``), а не поля модели.
"""

from __future__ import annotations

from dataclasses import replace

import pytest

from rob_box_music import material as mt
from rob_box_music.arrange import song
from rob_box_music.model import PitchEvent
from test_issue_3609_song_meter import beats, heard, score

NAMES = ("c", "c#", "d", "d#", "e", "f", "f#", "g", "g#", "a", "a#", "b")
#: Затакт темы — две восьмые — и её ноты, по четверти.
UPBEAT = (67, 69)
THEME = (72, 74, 76, 77, 79, 77, 76, 74, 72, 71, 72, 76, 74, 72, 71, 72)


def ringtone(*pitches) -> str:
    return "ref:d=4,o=5,b=120:" + ",".join(f"{NAMES[midi % 12]}{midi // 12 - 1}" for midi in pitches)


def notes(*rows):
    """``(midi, доля, долей)`` → ноты."""
    return tuple(PitchEvent(midi, beat, length, 2) for midi, beat, length in rows)


def with_pickup(material, *rows, voice="melody"):
    return replace(material, pickup=(mt.PartVoice(voice, notes(*rows)),))


def statement(start, theme=THEME):
    """Проведение темы с доли ``start``, перед ним затакт."""
    return ((UPBEAT[0], start - 1.0, 0.5), (UPBEAT[1], start - 0.5, 0.5),
            *((midi, start + beat, 1.0) for beat, midi in enumerate(theme)))


def lead(material, *references):
    """Начало мелодии песни: ``[(доля, midi)]``."""
    sound = heard(song.score_song(material, seed=1, references=references))
    return [(beat, midi) for beat, midi, _sus in sound["lead"]]


# ── затакт к первому такту пьесы ───────────────────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("meter, lead_in", [((4, 4), 4.0), ((2, 4), 4.0), ((3, 4), 3.0), ((6, 8), 3.0), ((3, 8), 1.5)])
def test_the_pickup_sounds_right_before_the_first_beat(meter, lead_in):
    """Две восьмые затакта — в конце вступления, вся пьеса — сразу за ним, на своих долях."""
    material = with_pickup(score(meter, 8), (67, -1.0, 0.5), (69, -0.5, 0.5))
    assert lead(material) == [(lead_in - 1.0, 67), (lead_in - 0.5, 69),
                              *((e.beat + lead_in, e.midi) for e in material.melody)]


def test_the_lead_in_gives_the_first_chord_of_the_piece():
    """Вальс: до затакта уже звучит «ум-па-па» на первом аккорде, а не тишина."""
    material = with_pickup(score((3, 4), 8), (67, -1.0, 1.0))
    sound = {role: [(beat, midi) for beat, midi, _sus in played if beat < 3.0]
             for role, played in heard(song.score_song(material, seed=1)).items()}
    assert [(beat, midi % 12) for beat, midi in sound["bass"]] == [(0.0, 0)]
    assert {midi % 12 for _beat, midi in sound["pad"]} == {0, 4, 7}
    assert {beat for beat, _midi in sound["pad"]} == {1.0, 2.0}
    assert [beat for beat, _midi in sound["kick"]] == [0.0]


def test_the_lead_in_belongs_to_the_first_verse():
    """Секции автора остаются на своих тактах: полный состав второй входит на её первой доле, а не тактом раньше."""
    sections = (mt.ScoreSection("A", 0, 5, "text"), mt.ScoreSection("B", 5, 6, "text"))
    material = with_pickup(score((3, 4), 11, sections=sections), (67, -1.0, 1.0))
    assert beats(heard(song.score_song(material, seed=1))["kick"]) == [18 + 3 * i for i in range(6)]


def test_a_pickup_longer_than_a_model_bar_has_room():
    """Такт 4/2 — восемь четвертей, и затакт бывает шесть: вступление растёт целыми тактами модели."""
    assert lead(with_pickup(score((4, 2), 8), (67, -6.0, 6.0)))[:2] == [(2.0, 67), (8.0, 72)]


def test_without_a_ringtone_the_piece_plays_from_its_beginning():
    """Затакта нет — ничего и не добавлено; вступление автора, где мелодия молчит, остаётся."""
    material = score((3, 4), 8)
    assert lead(material) == [(e.beat, e.midi) for e in material.melody]
    later = replace(material, melody=material.melody[13:])
    assert lead(later)[0] == (13.0, material.melody[13].midi)


# ── тема посреди пьесы ─────────────────────────────────────────────────────────────────────────────────────────

#: Прошлая фраза: тянется до самого затакта, вдоха перед ним нет.
TAIL = ((60, 0.0, 4.0), (64, 4.0, 2.0), (65, 6.0, 1.0))
#: Полминуты музыки после темы: песне есть что играть.
CODA = tuple((60, 48.0 + 2 * step, 2.0) for step in range(30))
STARTS_HERE = [(3.0, 67), (3.5, 69), (4.0, 72), (5.0, 74)]


def piece(*rows):
    """Пьеса на 4/4 с мелодией ``rows`` и :data:`CODA`."""
    return replace(score((4, 4), 27), melody=notes(*rows, *CODA))


def test_the_song_starts_with_the_upbeat_of_the_theme_and_not_with_the_tail_of_the_last_phrase():
    assert lead(piece(*TAIL, *statement(8.0)), ringtone(*UPBEAT, *THEME))[:4] == STARTS_HERE


@pytest.mark.parametrize("tail, start", [
    (((60, 0.0, 4.0), (64, 4.0, 2.0)), STARTS_HERE),  # после вдоха — это затакт, хоть рингтон его и не знает
    (TAIL, [(0.0, 72), (1.0, 74)]),  # вдоха нет: чья это нота, не понять
])
def test_a_ringtone_without_the_upbeat(tail, start):
    assert lead(piece(*tail, *statement(8.0)), ringtone(*THEME))[:len(start)] == start


def test_a_low_note_of_the_accompaniment_is_no_upbeat():
    """«Катюша»: перед темой мелодия молчит, и верхней нотой оказывается бас — двумя октавами ниже."""
    rows = ((60, 0.0, 4.0), (38, 7.0, 1.0), *statement(8.0)[2:])
    assert lead(piece(*rows), ringtone(*THEME))[:2] == [(0.0, 72), (1.0, 74)]


def test_a_ringtone_that_starts_with_another_note_does_not_cut_the_theme():
    """Рингтон начал тему с другой ноты: сравнение узнаёт её со второй, а песня играет с первой."""
    assert lead(piece(*TAIL, *statement(8.0)[2:]), ringtone(70, *THEME[1:]))[:2] == [(0.0, 72), (1.0, 74)]


def test_the_song_starts_with_the_first_statement_and_not_with_the_closest_one():
    """Второе проведение совпадает с рингтоном целиком, первое — кроме одной ноты: песня — с первого."""
    varied = (*THEME[:6], 75, *THEME[7:])
    rows = (*statement(8.0, varied), *statement(32.0)[:-1])
    assert lead(piece(*rows), ringtone(*UPBEAT, *THEME))[:4] == STARTS_HERE


def test_a_theme_in_the_first_bar_leaves_the_beginning_as_written():
    """Рингтон узнал тему со второй доли первого такта: то, что перед ней, — тоже начало пьесы."""
    rows = ((84, 0.0, 1.0), *((midi, 1.0 + beat, 1.0) for beat, midi in enumerate(THEME)))
    assert lead(piece(*rows), ringtone(*THEME))[:3] == [(0.0, 84), (1.0, 72), (2.0, 74)]


def test_an_echo_of_the_theme_at_the_very_end_does_not_cut_the_piece():
    """«Токката и фуга»: тема нашлась за семь секунд до конца — играла бы одна концовка."""
    before = tuple((60, 2.0 * step, 2.0) for step in range(40))
    material = replace(score((4, 4), 24), melody=notes(*before, *statement(81.0)[2:]))
    assert lead(material, ringtone(*THEME))[:2] == [(0.0, 60), (2.0, 60)]


def test_the_theme_in_another_voice_brings_its_own_pickup():
    """Тема нашлась в голосе партии (``hook.theme_start``): затакт — его, а не общей мелодии."""
    plain = replace(score((4, 4), 4), melody=notes(*((60, float(beat), 1.0) for beat in range(16))))
    voiced = replace(plain, voices=(mt.PartVoice("part:1", notes(*statement(0.0)[2:])),))
    material = replace(voiced, pickup=(mt.PartVoice("melody", notes((60, -1.0, 1.0))),
                                       mt.PartVoice("part:1", notes(*statement(0.0)[:2]))))
    assert lead(material, ringtone(*UPBEAT, *THEME))[:4] == STARTS_HERE
