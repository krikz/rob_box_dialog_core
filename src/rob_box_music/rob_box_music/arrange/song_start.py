"""Начало песни из партитуры: с какой ноты она звучит (rob_box_project#3609).

Песня начинается с темы — той, что в рингтонах произведения, — а тема часто с затакта: «Калинка», «К Элизе», «Турецкий
марш». Затакт к первому такту партитура хранит отдельно (``ScoreMaterial.pickup``), остальные стоят в конце прошлого
такта. Раньше песня начиналась с тактовой черты: первый затакт пропадал, а перед остальными звучал хвост прошлой фразы.

Затакту нужно место перед первым тактом, а тишина там звучала бы заминкой. Поэтому перед ним встаёт вступление:
аккомпанемент даёт первый аккорд, затакт ложится сверху.
"""

from __future__ import annotations

import math
from dataclasses import replace
from typing import List, Sequence, Tuple

from ..material import ScoreMaterial, bar_beats
from ..model import BEATS_PER_BAR, PitchEvent
from . import hook as hooks
from .song_meter import Count
from .theme_align import best_match, pitches

#: Тишина перед нотой, с которой начинается фраза, а не продолжается прошлая, долей; как у солиста хора
#: (``choir_parts.pickup``).
BREATH_BEATS = 0.4
#: Тема узнаётся в двух местах почти одинаково, когда разница меньше этой: песня — с первого; как у хора
#: (``choir.THEME_TIE``).
THEME_TIE = 0.1
#: Сколько первых нот темы сравнение могло не узнать: оно отдаёт место первой совпавшей.
_MISSED_MAX = 3
#: Затакт стоит рядом с темой, не дальше октавы (полутонов): ниже — нота аккомпанемента, пока мелодия молчит.
_NEAR = 12
#: Осталось играть меньше стольких секунд — рингтон узнал отголосок темы под конец пьесы: песня — с начала пьесы.
LEAST_SECONDS = 20
#: Прима вступительного аккорда: октава баса, в регистр песни её кладёт ``song``.
_ROOT_MIDI = 36
_EPS = 1e-9

Notes = Sequence[PitchEvent]


def _whole(material: ScoreMaterial) -> ScoreMaterial:
    """Материал, у голосов которого затакт стоит вместе с остальными нотами, на долях меньше нуля."""
    before = {voice.name: voice.events for voice in material.pickup}
    voices = tuple(replace(voice, events=(*before.get(voice.name, ()), *voice.events)) for voice in material.voices)
    return replace(material, melody=(*before.get("melody", ()), *material.melody), voices=voices, pickup=())


def _breath(melody: Notes, place: int) -> bool:
    """Перед нотой ``place`` — вдох."""
    ended = max((e.beat + e.dur_beats for e in melody[max(0, place - 4):place]), default=-math.inf)
    return melody[place].beat - ended >= BREATH_BEATS


def _near(melody: Notes, place: int, theme: int) -> bool:
    """Ноты от ``place`` до ноты ``theme`` — в том же регистре, что она."""
    return all(abs(e.midi - melody[theme].midi) <= _NEAR for e in melody[place:theme])


def _missed(heard: Sequence[int], themes: Sequence[Sequence[int]]) -> int:
    """Сколько нот темы прошло до первой узнанной — ``heard[0]``: номер ноты темы, от которой мелодия идёт дальше
    вровень с ней."""
    def same(theme: Sequence[int], skipped: int) -> int:
        return sum((note - heard[0] - step + theme[skipped]) % 12 == 0 for note, step in zip(heard, theme[skipped:]))
    tried = ((same(theme, skipped), -skipped) for theme in themes for skipped in range(min(_MISSED_MAX, len(theme))))
    return -max(tried)[1]


def _theme_note(melody: Notes, references: Sequence[str], match_min: float) -> int:
    """Номер первой ноты темы в её первом проведении: оно узнаётся почти так же, как лучшее."""
    themes: List[List[int]] = [pitches(shape) for shape in hooks.reference_contours(references)]
    midi = [event.midi for event in melody]
    found = best_match({"": midi}, themes)
    least = max(match_min, found[0] - THEME_TIE)
    while found is not None and found[0] >= least:
        place = found[2]
        found = best_match({"": midi[:place]}, themes)
    for _ in range(_missed(midi[place:], themes)):
        if place == 0 or _breath(melody, place) or not _near(melody, place - 1, place):
            break
        place -= 1
    return place


def _with_upbeat(melody: Notes, place: int, size: float) -> int:
    """Номер первой ноты затакта к ноте ``place``, если она на первой доле такта в ``size`` долей: ноты после вдоха в
    последней половине прошлого такта; нет их — сама ``place``. Тема в первом же такте пьесы — всё, что до неё, её
    начало: так его записал автор."""
    start = melody[place].beat
    if start < size - _EPS:
        return 0
    if start % size > _EPS:
        return place
    before = (i for i in range(place) if melody[i].beat >= start - size / 2 - _EPS)
    return next((i for i in before if _breath(melody, i) and _near(melody, i, place)), place)


def _upbeat(melody: Notes, start: float, size: float) -> Tuple[int, Tuple[PitchEvent, ...]]:
    """``(такт, затакт)`` мелодии, которая звучит с доли ``start``: началась она в последней половине такта — первый
    такт песни следующий, а ноты до него — затакт к нему."""
    bar = math.floor(start / size + _EPS)
    if bar >= 0 and start - bar * size < size / 2 - _EPS:
        return bar, ()
    first = (bar + 1) * size
    return bar + 1, tuple(replace(e, beat=e.beat - first) for e in melody if e.beat < first - _EPS)


def opening(material: ScoreMaterial, references: Sequence[str], match_min: float,
            bpm: int) -> Tuple[ScoreMaterial, int, Tuple[PitchEvent, ...]]:
    """С чего начать песню: ``(материал, такт, затакт)``. Мелодия материала — голос темы (``hook.theme_start``) без нот
    до неё; затакт — ноты перед первой долей такта, доли — от неё. Рингтонов ``references`` нет или от темы до конца
    меньше :data:`LEAST_SECONDS` — с начала пьесы."""
    size = bar_beats(material.meter)
    themed, beat = hooks.theme_start(_whole(material), references, match_min)
    melody = themed.melody
    place = 0 if beat is None else _with_upbeat(melody, _theme_note(melody, references, match_min), size)
    left = melody[-1].beat + melody[-1].dur_beats - melody[place].beat
    if place and left * 60 < LEAST_SECONDS * bpm:
        return opening(material, (), match_min, bpm)
    start = melody[place].beat
    if beat is None or not place and start < size:
        start = min(0.0, start)  # с начала пьесы, вместе с паузой перед первой нотой
    bar, upbeat = _upbeat(melody[place:], start, size)
    return replace(themed, melody=melody[place + len(upbeat):]), bar, upbeat


def lead_in(upbeat: Notes, count: Count) -> float:
    """Сколько долей вступления нужно затакту: такт пьесы, а у размера, который ложится в 4/4, — целые такты модели, на
    них стоит рисунок ударных. Затакта нет — ``0``."""
    if not upbeat:
        return 0.0
    size = float(BEATS_PER_BAR) if count.square else count.bar
    return size * math.ceil(-upbeat[0].beat / size - _EPS)


def led_in(material: ScoreMaterial, upbeat: Notes, beats: float) -> ScoreMaterial:
    """Материал со вступлением в ``beats`` долей: первый аккорд пьесы и его прима в басу, над ними затакт; сама пьеса
    сдвинута. Вступления нет или аккордов нет — материал как был."""
    if not beats or not material.chords:
        return material

    def later(events):
        return tuple(replace(e, beat=e.beat + beats) for e in events)
    first = material.chords[0]
    root = PitchEvent(_ROOT_MIDI + first.root_pc, 0.0, beats, 2)
    return replace(material, melody=later((*upbeat, *material.melody)),
                   chords=(replace(first, beat=0.0, dur_beats=beats), *later(material.chords)),
                   bass=(root, *later(material.bass)) if material.bass else ())


__all__ = ["BREATH_BEATS", "LEAST_SECONDS", "THEME_TIE", "lead_in", "led_in", "opening"]
