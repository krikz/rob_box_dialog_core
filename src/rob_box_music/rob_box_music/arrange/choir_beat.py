"""Битбокс под хор (rob_box_project#5542): рисунок такта знаками движка в размере песни."""

from __future__ import annotations

from typing import List, Mapping, Tuple

from .choir import Beat, ChoirSong

#: Рисунки такта 4/4: группа — пульс, в группе четыре шестнадцатых. ``>`` — акцент.
KIT: Mapping[str, str] = {
    "scratch": ". . . . | . . K t | K t . . | . . K .",
    "fill": "Pf> B . B | Pf> B . B | Pf> B . B | Pf Pf Pf> Pf>",
    "groove": "B> . . B | Pf> . B . | . B B . | Pf> . . .",
    "quiet": "B . B . | Pf . . . | B . B . | Pf . . .",
    "build": "B . B . | Pf . B . | B . B . | Pf . B .",
    "last": "B . B . | Pf . Pf . | Pf . Pf . | Pf Pf Pf> Pf>",
    "hit": "B> . . . | . . . . | . . . . | . . . .",
}
HATS: Mapping[str, str] = {
    "ticks": "t . t . | t . t . | t . t . | t . tss .",
    "crash": "kch . . . | tss . . . | tss . . . | tss . . .",
    "open": "tss . . . | tss . . . | tss . . . | tss . . .",
    "splash": "kch> . . . | . . . . | . . . . | . . . .",
}
#: Пульсов в такте → какие группы рисунка звучат; несколько строк — такты по очереди. Другого размера битбокс не бьёт.
PULSES: Mapping[float, Tuple[Tuple[int, ...], ...]] = {
    1: ((0,), (1,), (2,), (3,)), 2: ((0, 1), (2, 3)), 3: ((0, 1, 3),), 4: ((0, 1, 2, 3),), 5: ((0, 1, 2, 3, 3),),
    6: ((0, 1, 2, 1, 2, 3),), 7: ((0, 1, 2, 3, 0, 1, 3),),
}


def pulses(song: ChoirSong) -> float:
    """Ударов в такте; в 7/8 и 5/8 их не целое число — такой размер битбокс не бьёт."""
    return song.per_bar / song.pulse


def has_beat(song: ChoirSong) -> bool:
    return pulses(song) in PULSES


def _grid(song: ChoirSong) -> Tuple[Tuple[int, ...], int]:
    """Места четырёх знаков группы и шагов в пульсе: четверть делится на четыре, четверть с точкой — на шесть."""
    return ((0, 2, 4, 5), 6) if song.pulse > 1 else ((0, 1, 2, 3), 4)


def fitted(pattern: str, song: ChoirSong, turn: int = 0) -> Tuple[str, int]:
    """Рисунок 4/4 в размере песни: знаки движка и сколько шагов в такте. ``turn`` — какой по счёту такт куска."""
    groups = [group.split() for group in pattern.split("|")]
    orders = PULSES[pulses(song)]
    places, size = _grid(song)
    steps: List[str] = []
    for index in orders[turn % len(orders)]:
        row = ["."] * size
        for place, sign in zip(places, groups[index]):
            row[place] = sign
        steps += row
    return " ".join(steps), len(steps)


def beat_bar(song: ChoirSong, bar: int, kit: str, hats: str = "", turn: int = 0) -> List[Beat]:
    """Такт ``bar``: рисунок комплекта ``kit`` и тарелочек ``hats`` по именам; пусто — молчат."""
    if not has_beat(song):
        return []
    rows = ((kind, table[name]) for kind, table, name in (("kit", KIT, kit), ("hats", HATS, hats)) if name)
    return [Beat(kind, bar, *fitted(pattern, song, turn)) for kind, pattern in rows]


def bar_seconds(song: ChoirSong) -> float:
    return song.per_bar * 60.0 / song.bpm


def engine_bpm(song: ChoirSong, steps: int) -> float:
    """Темп для движка: у него шаг — шестнадцатая, а шагов в такте здесь столько, сколько вышло."""
    return 15.0 * steps / bar_seconds(song)


__all__ = ["HATS", "KIT", "PULSES", "bar_seconds", "beat_bar", "engine_bpm", "fitted", "has_beat", "pulses"]
