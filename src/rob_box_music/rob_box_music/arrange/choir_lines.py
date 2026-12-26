"""Строки слов партитуры (rob_box_project#5542): где песню со словами начать и где кончить.

Куски песни считаются тактами, а строка начинается до тактовой черты: «… pity, and | pity crying». Обрезанный по такту
хор замолкал на полуслове. Конец строки видно по знаку, по заглавной букве следующей и по паузе.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import List, Optional, Tuple

from .choir import ChoirSong

#: Конец строки ищется не дальше стольких секунд от места, где песню хотели кончить.
NEAR_SECONDS = 8.0
#: Слова с заглавной буквы в любом месте строки.
_ALWAYS_CAPITAL = ("I", "I'm", "I'll", "I've", "I'd")


@dataclass(frozen=True)
class Break:
    """Место между строками: прошлая кончилась на доле ``end``, следующая начинается с ``start``; ``cost`` — сколько
    секунд стоит неуверенность, что это конец строки."""

    end: float
    start: float
    cost: float


def line_breaks(song: ChoirSong) -> List[Break]:
    """Концы строк первого куплета; последний — конец слов."""
    verse = song.lyrics[0] if song.lyrics else ()
    out: List[Break] = []
    for index, (at, text, last) in enumerate(verse):
        following = verse[index + 1][0] if index + 1 < len(verse) else math.inf
        end = max((start + beats for _midi, start, beats in song.lead if at <= start < following), default=at)
        cost = 0.0 if following == math.inf else _cost(text, verse[index + 1][1], following - end)
        if last and cost is not None:
            out.append(Break(end, following, cost))
    return out


def _cost(text: str, after: str, rest: float) -> Optional[float]:
    """Насколько не похоже на конец строки; None — слово посреди неё."""
    mark = text.rstrip("\"'”’)»")[-1:]
    capital = after[:1].isupper() and after.rstrip(",.") not in _ALWAYS_CAPITAL
    if mark in tuple(".!?"):
        return 0.0
    if mark in tuple(",;:") and (capital or rest >= 1):
        return 2.0
    if capital and rest >= 0.5:
        return 3.0
    return 5.0 if capital or rest >= 1.5 or mark in tuple(",;:") else None


def whole_start(song: ChoirSong, first: int) -> float:
    """С какой доли поёт солист, если песня начата с такта ``first``: хвост прошлой строки не поётся."""
    start = first * song.per_bar
    entries = [one.start for one in line_breaks(song)] + [verse[0][0] for verse in song.lyrics[:1]]
    line = min((entry for entry in entries if entry >= start), default=math.inf)
    return line if song.seconds((line - start) / song.per_bar) <= NEAR_SECONDS else start


def whole_end(song: ChoirSong, bars: int, shortest: float, longest: float) -> Tuple[int, float]:
    """Сколько тактов петь и доля, с которой солист молчит: конец строки, ближайший к такту ``bars``. Песня при этом —
    от ``shortest`` до ``longest`` секунд; строки рядом не кончаются — как было."""
    def size(one: Break) -> int:
        return max(1, math.ceil(one.end / song.per_bar - 1e-6))

    near = [one for one in line_breaks(song) if shortest <= song.seconds(size(one)) <= longest
            and abs(song.seconds(size(one) - bars)) <= NEAR_SECONDS]
    if not near:
        return bars, math.inf
    best = min(near, key=lambda one: abs(song.seconds(size(one) - bars)) + one.cost)
    return size(best), best.start


__all__ = ["Break", "NEAR_SECONDS", "line_breaks", "whole_end", "whole_start"]
