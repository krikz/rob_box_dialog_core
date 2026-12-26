"""Такт песни: пьеса звучит в своём размере (rob_box_project#3609).

Песня играется вне сета, стыковать её не с чем, поэтому её ноты в 4/4 не переводятся (этим заняты сеты,
``knowledge.METER_MODES``): они стоят на долях автора и в его темпе. Такт модели (``BEATS_PER_BAR``) для песни — только
сетка рендера: куплет вальса начинается там, где он начался у автора, хоть посреди такта модели. О размере знают
три вещи, и все они здесь: на каких долях бьют ударные (:func:`drum_steps`), какими ударами звучит аккорд
(:func:`accompany`) и где в тактах модели стоят куплеты (:func:`verse_form`).

Счёт такта (:class:`Count`) — по числителю. Степень двойки (4/4, 2/2, 2/4, 4/2) ложится в рисунок 4/4
(``knowledge.SONG_SCORE_DRUMS``): такие песни берут его, как и раньше. Больше трёх и кратно трём (6/8, 9/8, 12/8) —
сложный размер, доля счёта из трёх единиц. Остальные (3/4, 3/8, 3/2, 5/4, 7/8) считают по единице.
"""

from __future__ import annotations

import bisect
import math
from dataclasses import dataclass
from typing import Dict, FrozenSet, Iterator, List, Sequence, Tuple

from .. import knowledge as kn
from ..material import song_meter
from ..model import BEATS_PER_BAR, STEPS_PER_BAR, Form, PitchEvent, Section

STEP_BEATS = BEATS_PER_BAR / STEPS_PER_BAR
#: Аккорд песни: ``(доля начала, долей, обращение)``.
Span = Tuple[float, float, Tuple[int, ...]]


@dataclass(frozen=True)
class Count:
    """Счёт такта: ``units`` единиц по ``unit`` четвертей, в доле счёта ``pulse`` единиц."""

    units: int
    unit: float
    pulse: int

    @property
    def bar(self) -> float:
        """Длина такта в четвертях."""
        return self.units * self.unit

    @property
    def square(self) -> bool:
        """Такт ложится в рисунок ударных 4/4."""
        return self.units & (self.units - 1) == 0


@dataclass(frozen=True)
class Verse:
    """Куплет песни: доли формы от ``start`` до ``end``, состав и энергия — строка ``knowledge.SONG_VERSES``."""

    name: str
    energy: int
    roles: FrozenSet[str]
    start: float
    end: float


def count_of(meter: Tuple[int, int]) -> Count:
    """Счёт размера ``meter``; единица короче 16-й на сетку песни не ложится — ``ValueError``."""
    units, note = meter
    if not song_meter(meter):
        raise ValueError(f"размер {units}/{note}: единица такта не на сетке 16-х")
    return Count(units, BEATS_PER_BAR / note, 3 if units > 3 and units % 3 == 0 else 1)


def strokes(count: Count) -> Dict[str, Tuple[int, ...]]:
    """Роль ударных → единицы такта, на которых она бьёт. Простой такт — «ум-па-па»: бочка на первую единицу, хэты на
    остальные. Сложный — хэты на каждую единицу, бочка и клэп по очереди на доли счёта; если долей нечётное число
    (9/8), чередование сбило бы первую — бочка только на ней."""
    every = tuple(range(count.units))
    if count.pulse == 1:
        return {"kick": every[:1], "hats": every[1:]}
    pulses = every[::count.pulse]
    if len(pulses) % 2:
        return {"kick": every[:1], "hats": every}
    return {"kick": pulses[::2], "clap": pulses[1::2], "hats": every}


def bars_of(verse: Verse, count: Count) -> List[float]:
    """Первые доли тактов куплета."""
    return [verse.start + i * count.bar for i in range(int(round((verse.end - verse.start) / count.bar)))]


def drum_steps(verses: Sequence[Verse], count: Count) -> Dict[str, List[int]]:
    """Роль ударных → её шаги 16-х от начала формы, только в куплетах, где роль звучит."""
    out: Dict[str, List[int]] = {}
    for role, units in strokes(count).items():
        beats = [bar + unit * count.unit for verse in verses if role in verse.roles
                 for bar in bars_of(verse, count) for unit in units]
        if beats:
            out[role] = [int(round(beat / STEP_BEATS)) for beat in beats]
    return out


def _units(verses: Sequence[Verse], count: Count) -> Iterator[Tuple[float, int]]:
    """``(доля, номер единицы в такте)`` по всей песне."""
    for verse in verses:
        for bar in bars_of(verse, count):
            for unit in range(count.units):
                yield bar + unit * count.unit, unit


def _strike(tones: Sequence[int], beat: float, unit: int, count: Count, left: float) -> List[PitchEvent]:
    """Удар аккорда ``tones`` (снизу вверх) на единице ``unit`` такта; ``left`` — сколько долей аккорду ещё звучать."""
    if count.pulse > 1:
        step = unit % count.pulse
        return [PitchEvent(tones[step % len(tones)], beat, min(count.unit, left), 2 if step else 3)]
    length = min(count.unit * kn.SONG_STAB_SHARE, left)
    return [PitchEvent(tone, beat, length, 2) for tone in tones] if unit else []


def accompany(spans: Sequence[Span], verses: Sequence[Verse], count: Count) -> List[PitchEvent]:
    """Аккорды ``spans`` ударами такта. Простой такт: аккорд целиком на каждой единице, кроме первой, — её берёт бас;
    удар короткий (``knowledge.SONG_STAB_SHARE`` единицы). Сложный: ломаный аккорд, на каждой единице — следующий голос
    снизу вверх, с каждой доли счёта заново. Удар не заходит на следующий аккорд; аккорда на доле нет — молчит."""
    starts = [start for start, _beats, _voicing in spans]
    out: List[PitchEvent] = []
    for beat, unit in _units(verses, count):
        at = bisect.bisect_right(starts, beat + 1e-9) - 1
        left = starts[at] + spans[at][1] - beat if at >= 0 else 0.0
        if left > 1e-9:
            out += _strike(sorted(spans[at][2]), beat, unit, count, left)
    return out


def fitting(verses: Sequence[Verse]) -> List[Verse]:
    """Куплеты, которые входят в самую длинную песню (``knowledge.SONG_MAX_BARS``): режется целыми куплетами."""
    kept = [verse for verse in verses if verse.end <= kn.SONG_MAX_BARS * BEATS_PER_BAR]
    if not kept:
        raise ValueError(f"первый куплет длиннее {kn.SONG_MAX_BARS} тактов")
    return kept


def verse_form(verses: Sequence[Verse], count: Count) -> Form:
    """Секции модели по куплетам. Куплет начался посреди такта модели — секция открывается с начала этого такта, и роль,
    что входит с куплетом, не теряет первую долю: до неё молчит сам рисунок (:func:`drum_steps`). Конец формы — такт
    модели, где кончилась последняя доля; куплет короче такта модели своей секции не получает."""
    edges = [int(verse.start // BEATS_PER_BAR) for verse in verses]
    edges.append(int(math.ceil(verses[-1].end / BEATS_PER_BAR)))
    sections = tuple(Section(verse.name, last - first, verse.energy, verse.roles, False)
                     for verse, first, last in zip(verses, edges, edges[1:]) if last > first)
    return Form(sections, kind=kn.FORM_SONG, bar_beats=float(BEATS_PER_BAR) if count.square else count.bar)


__all__ = ["Count", "Span", "Verse", "accompany", "bars_of", "count_of", "drum_steps", "fitting", "strokes",
           "verse_form"]
