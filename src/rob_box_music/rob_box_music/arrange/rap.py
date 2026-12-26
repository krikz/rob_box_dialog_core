"""Рэп голосом Химеры (rob_box_project#5542, шаг 4): строки → флоу, на какую шестнадцатую ляжет каждый слог.

Речь с паузами по тактам остаётся прозой: строка начинается вовремя, а слоги в ней идут как придётся. Здесь ударный слог
встаёт на долю, а рифма — на последнюю долю строки, туда, где малый. Место слогов ищет :func:`.verse.line_steps`, то же,
что у песен, только шаг вдвое мельче. Высота — говорком: ударный слог подскакивает и падает, нечётная строка кончается
вверх, чётная — вниз.

Строка занимает такт; под быстрый бит — полтора или два: чаще шести слогов в секунду слов не разобрать. Слоги с
ударениями даёт движок голоса (``chimera syllables``), поёт он же (``render.chimera.clip_job``), сводит робот.
"""

from __future__ import annotations

import json
import math
import random
from dataclasses import dataclass, replace
from types import MappingProxyType
from typing import Any, List, Mapping, Sequence, Tuple

from .choir import Clip, Sound
from .verse import BREATH, SHORT_ACCENT, Meter, Syllable, line_steps, syllables_of

Items = Sequence[Mapping[str, Any]]  # слоги строки — ответ движка

PER_BAR = 4
STEP = 0.25  # шестнадцатая, доли
#: Слогов в строке: длиннее — читается двумя половинами, иначе вдохнуть негде.
LONGEST = 13
#: Сколько долей занимает строка: наименьшее, при котором в секунду не больше :data:`FASTEST` слогов. Все кончаются на
#: слабой доле — там малый, и рифма бьёт вместе с ним.
LINE_BEATS: Tuple[int, ...] = (4, 6, 8)
FASTEST = 6.6
#: Слог тянется не дольше, секунд, — ударный и безударный: рэп говорят, а не поют.
LONGEST_NOTE_S = (0.5, 0.3)
#: Короче последний слог куплета не обрывается, секунд: не влез до тишины — звучит как есть, следующий куплет встанет
#: тактом позже.
SHORTEST_NOTE_S = 0.12
#: С какого шага может вступить куплет: перед гласным стоят согласные, и на самом такте они остались бы за его краем.
_ENTRY_STEP = 1
#: Сила шестнадцатых двух долей: у рэпа главная — вторая, на ней малый.
_WEIGHTS: Tuple[float, ...] = (0.9, 0.0, 0.45, 0.05, 1.0, 0.0, 0.45, 0.1)
#: Насколько охотнее слог встаёт на последнюю долю строки: там рифма.
_RHYME_PULL = 2.0
#: Середина голоса, миди: тело движка → говорок.
PITCH: Mapping[str, float] = MappingProxyType({"male": 45.5, "female": 56.5, "child": 62.0})

#: Говорок, полутонов: на сколько выше ударный слог, на сколько опускается строка к концу, разброс.
_LIFT, _SLOPE, _SPREAD = 4.0, 2.0, 0.6
#: Рифма: (выше середины, изгиб в начале гласного, в конце) — у строки, которая кончается вверх, и вниз.
_UP, _DOWN = (4.0, -2.0, 1.5), (1.5, 1.5, -5.0)


@dataclass(frozen=True)
class Flow:
    """Куплет: ``lines`` — (доля от его начала, строка), ``beats`` — сколько долей он занимает, ``bpm`` — темп."""

    bpm: float
    beats: int
    lines: Tuple[Tuple[float, Clip], ...]

    @property
    def bars(self) -> int:
        return math.ceil(self.beats / PER_BAR)

    @property
    def seconds(self) -> float:
        """До начала следующего куплета: целые такты."""
        return self.bars * PER_BAR * 60.0 / self.bpm

    @property
    def ends_s(self) -> float:
        """Когда смолкает последний слог, секунд от начала."""
        return max(at + note[1] + note[2] for at, clip in self.lines for note in clip.notes) * 60.0 / self.bpm


def rap_flow(lines: Sequence[Items], bar_s: float, body: str = "male", seed: int = 0, tail_s: float = 0.0) -> Flow:
    """Куплет под такт ``bar_s`` секунд. ``tail_s`` — столько тишины нужно перед следующим тактом: тогда ровно с него
    начнётся следующий куплет. Слогов нет или такт не назван — :class:`ValueError`."""
    parts = [part for line in lines if line for part in halves(line)]
    if not parts or bar_s <= 0:
        raise ValueError("рэпу нужны слоги и такт")
    beat_s = bar_s / PER_BAR
    beats = line_beats(max(map(len, parts)), beat_s)
    meter = Meter(_WEIGHTS, round(beats / STEP) // len(_WEIGHTS))
    flow = Flow(60.0 / beat_s, beats * len(parts), ())
    end = (flow.seconds - tail_s) / beat_s / STEP - meter.steps * (len(parts) - 1)  # последней строке, шагов
    chance = random.Random(seed)
    placed: List[Tuple[float, Clip]] = []
    steps: Tuple[int, ...] = (meter.steps - BREATH + _ENTRY_STEP,)  # «прошлая строка» первой: затакта у куплета нет
    for index, items in enumerate(parts):
        line = syllables_of(items)
        steps = line_steps(line, meter, chance, (meter.steps - PER_BAR,), after=steps, pull=_RHYME_PULL)
        lengths = _lengths(line, steps, end if index == len(parts) - 1 else meter.steps, beat_s * STEP)
        notes = tuple((midi, (at - steps[0]) * STEP, length * STEP, sound) for (midi, sound), at, length
                      in zip(_talk(line, index % 2 == 0, PITCH[body], chance), steps, lengths))
        placed.append((index * beats + steps[0] * STEP, Clip(body, notes, vibrato=0.0)))
    return replace(flow, lines=tuple(placed))


def line_beats(syllables: int, beat_s: float) -> int:
    """Долей на строку из стольких слогов; последняя доля — вдох."""
    return next((beats for beats in LINE_BEATS if syllables <= FASTEST * (beats - 1) * beat_s), LINE_BEATS[-1])


def halves(line: Items) -> List[Items]:
    """Длинная строка — двумя: по границе слова ближе к середине, охотнее там, где в ней пауза."""
    cuts = [at for at in range(1, len(line)) if line[at - 1].get("wordEnd")]
    if len(line) <= LONGEST or not cuts:
        return [line]
    best = min(cuts, key=lambda at: (abs(2 * at - len(line)) // 4, not line[at - 1].get("phraseEnd")))
    return [part for half in (line[:best], line[best:]) for part in halves(half)]


def _lengths(line: Sequence[Syllable], steps: Sequence[int], end: float, step_s: float) -> List[float]:
    """Сколько шагов звучит каждый слог: до следующего, но не дольше :data:`LONGEST_NOTE_S`; последний — до ``end``."""
    longest = [LONGEST_NOTE_S[syllable.accent < SHORT_ACCENT] / step_s for syllable in line]
    last = end if end - steps[-1] >= SHORTEST_NOTE_S / step_s else math.inf
    return [min(following - at, most) for at, following, most in zip(steps, [*steps[1:], last], longest)]


def _talk(line: Sequence[Syllable], rising: bool, base: float, chance: random.Random) -> List[Tuple[float, Sound]]:
    """Высота и слог с изгибами голоса: ударные выше, строка опускается, рифма — вверх или вниз."""
    accents = [index for index, syllable in enumerate(line) if syllable.accent >= SHORT_ACCENT]
    rhyme = accents[-1] if accents else len(line) - 1
    lift, scoop, fall = _UP if rising else _DOWN
    out: List[Tuple[float, Sound]] = []
    for index, syllable in enumerate(line):
        low = base - _SLOPE * index / max(1, len(line) - 1)
        if index == rhyme:
            out.append((base + lift, _bent(syllable.sound, scoop, fall)))
        elif index > rhyme:  # хвост женской рифмы держит, куда ушёл голос
            out.append((base + lift + min(0.0, fall), _bent(syllable.sound, 0.0, -1.0)))
        elif syllable.accent >= SHORT_ACCENT:
            high = low + _LIFT * syllable.accent + chance.uniform(-_SPREAD, _SPREAD)
            out.append((high, _bent(syllable.sound, -1.5, -2.5)))
        else:
            out.append((low - 0.5 + chance.uniform(-_SPREAD, _SPREAD), _bent(syllable.sound, 0.0, -0.7)))
    return out


def _bent(sound: Sound, start: float, end: float) -> Sound:
    """Слог, гласный которого начинается на ``start`` и кончается на ``end`` полутонов от своей ноты."""
    bends = [{"at": at, "st": st, "len": share, "max": most}
             for at, st, share, most in (("start", start, 0.35, 0.07), ("end", end, 0.5, 0.15)) if st]
    return replace(sound, raw=json.dumps({**json.loads(sound.raw), "pitch": bends}, ensure_ascii=False))


__all__ = ["FASTEST", "Flow", "LINE_BEATS", "LONGEST", "LONGEST_NOTE_S", "PITCH", "halves", "line_beats", "rap_flow"]
