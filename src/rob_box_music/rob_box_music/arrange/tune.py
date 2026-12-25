"""Мелодия на слова (rob_box_project#5542): какую ноту поёт каждый слог новой песни.

Ступени считаются от тоники: 0 — она сама, 7 — октавой выше, −3 — квинта снизу. Строку за строкой ведёт динамическое
программирование: шаги такие, какие бывают в песнях (:data:`_MOVES`), на сильных и долгих нотах — звук аккорда, строка
идёт дугой, похожие строки поются похоже, конец куска устойчив. Из нескольких мелодий остаётся самая складная
(:func:`oddity`). Случай берётся только из ``chance``: то же зерно — та же песня.
"""

from __future__ import annotations

import math
import random
from dataclasses import dataclass
from typing import Dict, List, Mapping, Sequence, Tuple

from .choir import Note
from .verse import SHORT_ACCENT, STEP, Meter, Syllable

#: Полутоны ступеней лада.
SCALES: Mapping[str, Tuple[int, ...]] = {"major": (0, 2, 4, 5, 7, 9, 11), "minor": (0, 2, 3, 5, 7, 8, 10)}
#: На доминанте седьмая ступень — на полтона ниже тоники и в миноре.
_DOMINANT, _SEVENTH, _LEADING_TONE = 4, 6, 11

#: Каким шагом мелодия идёт после прошлого, %: строка — прошлый шаг −5…5 ступеней, столбец — новый. Сосчитано по
#: 142 120 переходам в 3565 мелодиях каталога рингтонов.
_MOVES: Tuple[Tuple[int, ...], ...] = (
    (0, 1, 1, 2, 3, 20, 18, 10, 12, 13, 13), (1, 1, 1, 1, 4, 31, 9, 15, 9, 16, 6),
    (0, 1, 1, 6, 10, 24, 14, 10, 19, 7, 5), (0, 1, 4, 9, 15, 22, 12, 21, 6, 4, 2),
    (1, 2, 3, 11, 35, 16, 21, 5, 3, 2, 1), (1, 1, 3, 7, 14, 43, 12, 7, 4, 3, 1),
    (2, 3, 4, 10, 26, 14, 28, 7, 2, 1, 0), (2, 4, 3, 24, 16, 20, 15, 11, 4, 1, 1),
    (1, 2, 16, 6, 21, 27, 13, 8, 1, 2, 0), (2, 21, 2, 10, 23, 22, 8, 2, 4, 1, 1),
    (13, 3, 3, 14, 33, 21, 4, 4, 1, 0, 0),
)
_LEAP = 5  # дальше мелодия не прыгает
_STUCK = 1.0  # третья одинаковая нота подряд
#: Прошлый шаг и новый → цена.
_MOVE_COST: Mapping[Tuple[int, int], float] = {
    (before - _LEAP, move - _LEAP): -0.6 * math.log(max(share, 0.4) / 100) + (_STUCK if before == move == _LEAP else 0.0)
    for before, row in enumerate(_MOVES) for move, share in enumerate(row)}

#: Чужой аккорду звук: на сильной или долгой ноте, на слабой короткой, и если с него не ушли соседней ступенью.
_CLASH, _PASSING, _UNRESOLVED = 4.0, 0.5, 1.6
#: Сила доли и длина ноты (в восьмых), с которых звук аккорда обязателен.
_STRONG, _LONG = 0.8, 3
_ARC, _OFF_ARC = 1.6, 0.13  # высота дуги строки, ступеней, и цена ступени в стороне от неё
_EARLY_HOME, _NO_CLOSE = 2.5, 7.0  # строка кончилась на тонике раньше времени; кусок — не на своей ступени
_AGAINST_WORD = 0.35  # безударный слог выше ударного соседа, за ступень
_AFTER_BREATH = 0.35  # какая доля цены шага остаётся через вдох между строками
_WAVE = 1.3  # разброс цен от зерна
_DRAFTS = 16
#: Вдох в конце строки и самая долгая нота, в восьмых.
_BREATH, _LONGEST = 1, 6
#: С какой силой второй куплет держится мелодии первого.
_KEPT = 2.2
#: На сколько ступеней может сдвинуться повтор первой строки во второй.
_SEQUENCE = (-1, 0, 1, 2)

#: Напев строки: восьмая от её начала → ступень.
Contour = Mapping[int, int]


@dataclass(frozen=True)
class Shape:
    """Рисунок куска: нижняя и верхняя ступень, середина, ступени последней ноты; строка → (образец, сила сходства)."""

    low: int
    high: int
    middle: float
    close: Tuple[int, ...]
    alike: Mapping[int, Tuple[int, float]]


VERSE = Shape(-3, 5, 1.2, (4, 1, 6), {1: (0, 0.4), 2: (0, 1.4)})
CHORUS = Shape(-1, 9, 4.2, (0,), {1: (0, 0.5), 2: (0, 1.8)})


@dataclass(frozen=True)
class Place:
    """Где поётся слог: восьмая от начала строки, длина до следующего, сила доли, аккорд, место в строке 0..1."""

    at: int
    length: int
    accent: float
    weight: float
    chord: int
    rise: float

    @property
    def held(self) -> bool:
        return self.weight >= _STRONG or self.length >= _LONG


@dataclass(frozen=True)
class SungLine:
    """Строка с ритмом: слоги, их восьмые от начала строки и аккорды — поровну на строку."""

    syllables: Tuple[Syllable, ...]
    steps: Tuple[int, ...]
    chords: Tuple[int, ...]
    meter: Meter

    def places(self) -> List[Place]:
        ends = (*self.steps[1:], max(self.meter.steps, self.steps[-1] + 1))
        size = self.meter.steps // len(self.chords)
        last = max(1, len(self.steps) - 1)
        return [Place(at, end - at, syllable.accent, self.meter.weight(at),
                      self.chords[min(max(at, 0) // size, len(self.chords) - 1)], index / last)
                for index, (syllable, at, end) in enumerate(zip(self.syllables, self.steps, ends))]


# ── Ступени и аккорды ───────────────────────────────────────────────────────────────────────────────────────────

def semitones(degree: int, chord: int, mode: str) -> int:
    """Ступень → полутоны от тоники; на доминанте седьмая ступень повышена и в миноре."""
    octave, step = divmod(degree, 7)
    leading = step == _SEVENTH and chord == _DOMINANT
    return 12 * octave + (_LEADING_TONE if leading else SCALES[mode][step])


def triad(chord: int, mode: str) -> Tuple[int, ...]:
    """Трезвучие на ступени ``chord``: полутоны 0..11 от тоники, первым — основной тон."""
    return tuple(semitones(chord + step, chord, mode) % 12 for step in (0, 2, 4))


def _in_chord(degree: int, chord: int) -> bool:
    return (degree - chord) % 7 in (0, 2, 4)


# ── Цена мелодии ────────────────────────────────────────────────────────────────────────────────────────────────

def _bounded(move: int) -> int:
    return max(-_LEAP, min(_LEAP, move))


def _note_cost(place: Place, degree: int, middle: float) -> float:
    """Цена ступени самой по себе: аккорд и дуга строки."""
    arc = middle + _ARC * (math.sin(math.pi * place.rise) - 0.5)
    cost = _OFF_ARC * (degree - arc) ** 2
    if not _in_chord(degree, place.chord):
        cost += _CLASH if place.held else _PASSING
    return cost


def _step_cost(now: Place, then: Place, here: int, there: int) -> float:
    """Цена шага ``here`` → ``there``, какой бы шаг ни был до него: разрешение чужого звука и ударение слова."""
    move = there - here
    cost = _UNRESOLVED if abs(move) > 1 and not _in_chord(here, now.chord) else 0.0
    if (now.accent >= SHORT_ACCENT) != (then.accent >= SHORT_ACCENT):
        cost += _AGAINST_WORD * max(0, move if now.accent > then.accent else -move)
    return cost


def _lean(costs: Mapping[int, float], at: int, contour: Contour, pull: float) -> Dict[int, float]:
    """Цены слога с тягой к напеву похожей строки: на её ноте — в полную силу, внутри ноты — вполсилы."""
    start = max((spot for spot in contour if spot <= at), default=min(contour))
    force = pull if start == at else pull / 2
    return {degree: cost + force * min(3, abs(degree - contour[start])) for degree, cost in costs.items()}


def _walk(places: Sequence[Place], notes: Sequence[Mapping[int, float]], before: Tuple[int, int]) -> Tuple[int, ...]:
    """Самая дешёвая мелодия строки; состояние — две последние ступени, ``before`` — конец прошлой строки."""
    came = _bounded(before[1] - before[0])
    costs = {there: {before[1]: cost + _AFTER_BREATH * _MOVE_COST[came, _bounded(there - before[1])]}
             for there, cost in notes[0].items()}
    trail: List[Dict[Tuple[int, int], int]] = []
    for now, then, note in zip(places, places[1:], notes[1:]):
        best: Dict[int, Dict[int, float]] = {there: {} for there in note}
        back: Dict[Tuple[int, int], int] = {}
        for here, olds in costs.items():
            for there in range(max(here - _LEAP, min(note)), min(here + _LEAP, max(note)) + 1):
                cost, back[here, there] = min((spent + _MOVE_COST[_bounded(here - old), there - here], old)
                                              for old, spent in olds.items())
                best[there][here] = cost + note[there] + _step_cost(now, then, here, there)
        costs = best
        trail.append(back)
    here = min(costs, key=lambda degree: min(costs[degree].values()))
    path = [here]
    old = min(costs[here], key=costs[here].__getitem__)
    for back in reversed(trail):
        path.append(old)
        old, here = back[old, here], old
    return tuple(reversed(path))


# ── Мелодия куска ───────────────────────────────────────────────────────────────────────────────────────────────

def _draft(lines: Sequence[SungLine], shape: Shape, chance: random.Random,
           kept: Sequence[Contour]) -> List[Tuple[int, ...]]:
    """Один вариант: строки по порядку, каждая — от конца прошлой и с оглядкой на свой образец."""
    start = round(shape.middle)
    before = (start, start)
    contours: List[Contour] = []
    out: List[Tuple[int, ...]] = []
    for index, line in enumerate(lines):
        places = line.places()
        notes = [{degree: _note_cost(place, degree, shape.middle) + chance.uniform(0.0, _WAVE)
                  for degree in range(shape.low, shape.high + 1)} for place in places]
        model, pull = _model(index, shape, contours, kept, chance)
        if model:
            notes = [_lean(costs, place.at, model, pull) for place, costs in zip(places, notes)]
        closing = index == len(lines) - 1
        notes[-1] = {degree: cost + _ending_cost(degree, closing, shape) for degree, cost in notes[-1].items()}
        degrees = _walk(places, notes, before)
        before = (before[1], degrees[-1]) if len(degrees) == 1 else (degrees[-2], degrees[-1])
        contours.append(dict(zip(line.steps, degrees)))
        out.append(degrees)
    return out


def _model(index: int, shape: Shape, sung: Sequence[Contour], kept: Sequence[Contour],
           chance: random.Random) -> Tuple[Contour, float]:
    """На что похожа строка: та же строка прошлого куплета, иначе — уже спетая строка этого куска."""
    if index < len(kept):
        return kept[index], _KEPT
    if index not in shape.alike:
        return {}, 0.0
    model, pull = shape.alike[index]
    shift = chance.choice(_SEQUENCE) if index == 1 else 0
    return {at: degree + shift for at, degree in sung[model].items()}, pull


def _ending_cost(degree: int, closing: bool, shape: Shape) -> float:
    if closing:
        return 0.0 if degree % 7 in shape.close else _NO_CLOSE
    return _EARLY_HOME if degree % 7 == 0 else 0.0


#: Какой бывает мелодия куска: доля нот на месте, шагов на ступень, на терцию и скачков — от и до.
_USUAL = ((0, 0, 0.10, 0.30), (1, 1, 0.40, 0.62), (2, 2, 0.10, 0.28), (3, 99, 0.05, 0.18))
#: Сколько в ней разных ступеней и от нижней до верхней.
_VARIETY, _SPAN = (5, 8), (5, 8)


def oddity(degrees: Sequence[int], accents: Sequence[float]) -> float:
    """Насколько мелодия не похожа на песню: 0 — всё в обычных пределах."""
    moves = [abs(there - here) for here, there in zip(degrees, degrees[1:])]
    shares = [(sum(low <= move <= high for move in moves) / max(1, len(moves)), least, most)
              for low, high, least, most in _USUAL]
    top = max(degrees)
    peaks = [accent for degree, accent in zip(degrees, accents) if degree == top]
    return (10.0 * sum(_outside(share, least, most) for share, least, most in shares)
            + 0.7 * _outside(len(set(degrees)), *_VARIETY) + 0.7 * _outside(top - min(degrees), *_SPAN)
            + 0.4 * max(0, len(peaks) - 3) + (0.6 if max(peaks) < SHORT_ACCENT else 0.0))


def _outside(value: float, least: float, most: float) -> float:
    return max(least - value, value - most, 0.0)


def tune(lines: Sequence[SungLine], shape: Shape, chance: random.Random,
         kept: Sequence[Contour] = ()) -> List[Tuple[int, ...]]:
    """Ступени слогов по строкам; ``kept`` — напевы строк прошлого куплета: новый поётся на ту же мелодию."""
    accents = [syllable.accent for line in lines for syllable in line.syllables]
    drafts = [_draft(lines, shape, chance, kept) for _ in range(1 if kept else _DRAFTS)]
    return min(drafts, key=lambda rows: oddity([degree for row in rows for degree in row], accents))


def notes_of(lines: Sequence[SungLine], degrees: Sequence[Sequence[int]], tonic: int, mode: str) -> List[Note]:
    """Ступени → ноты: миди, доля от начала куска, длина."""
    rows = [[(place.at, tonic + semitones(degree, place.chord, mode)) for place, degree in zip(line.places(), row)]
            for line, row in zip(lines, degrees)]
    return timed(rows, lines[0].meter.steps)


def timed(rows: Sequence[Sequence[Tuple[int, float]]], steps: int) -> List[Note]:
    """Строки по ``steps`` восьмых, слог — (восьмая от начала строки, миди) → ноты куска: слог тянется до следующего,
    в конце строки — до её края, но перед следующей строкой — вдох."""
    entries = [number * steps + row[0][0] for number, row in enumerate(rows)][1:]
    out: List[Note] = []
    for number, row in enumerate(rows):
        ends = (*(at for at, _midi in row[1:]), max(steps, row[-1][0] + 1))
        room = entries[number] - _BREATH - number * steps if number < len(entries) else math.inf
        out += [(midi, (number * steps + at) * STEP, max(1, min(end - at, room - at, _LONGEST)) * STEP)
                for (at, midi), end in zip(row, ends)]
    return out


__all__ = ["CHORUS", "Contour", "SCALES", "Shape", "SungLine", "VERSE", "notes_of", "oddity", "semitones", "timed",
           "triad", "tune"]
