"""Битбокс (rob_box_project#5542): номер битбоксера и петля под рэп — всё, что в них звучит, сделано ртом.

Номер (:func:`routine`) собирается слоями, как у битбоксера с лупером: удары → тарелочки → бас → подпевки → сбивка →
всё сразу. Петля (:func:`rap_loop`) — удары, бас и тихие подпевки; её темп — такой, в котором строка рэпа ложится в один
такт, а середина оставлена словам. На выходе тот же :class:`ChoirPlan`, что у хора: задания движку — ``render.chimera``,
сведение — у робота. Чем стили отличаются, записано в :data:`GROOVES`; код по стилю не ветвится.
"""

from __future__ import annotations

import random
from dataclasses import dataclass
from types import MappingProxyType
from typing import FrozenSet, List, Mapping, Sequence, Tuple

from .choir import (DA, DUM, HEY, OOH, Beat, ChoirPlan, ChoirSong, HitGain, Note, SungNote, Voice, pads, riff_words,
                    scat_words, sung_by)
from .choir_beat import fitted
from .choir_parts import STYLES, finished, sung_voice

PER_BAR = 4.0
STEP = 0.25  # шестнадцатая, доли
#: Партии поются кусками по столько тактов: одинаковые куски движок поёт один раз.
CHUNK = 2

Hit = Tuple[int, int, int]  # (шестнадцатая, сколько шестнадцатых, полутонов вверх)


@dataclass(frozen=True)
class Groove:
    """Стиль: темп, тоники баса на выбор (миди), рисунки ударов по тактам, тарелочки, аккорды по тактам (полутонов от
    тоники, лад), рисунки баса на такт — от основного тона аккорда, риффы на два такта — от тоники. ``growl`` — во
    «всём сразу» бас ещё и рычит через перегруз."""

    bpm: float
    roots: Tuple[int, ...]
    kit: Tuple[str, ...]
    hats: str
    chords: Tuple[Tuple[int, str], ...]
    bass: Tuple[Tuple[Hit, ...], ...]
    riffs: Tuple[Tuple[Hit, ...], ...]
    growl: bool = False


#: Рисунки — знаки движка: ``B`` бочка, ``Pf`` малый, ``K`` римшот, ``^K`` малый на вдохе, ``t`` и ``tss`` тарелочки,
#: ``!`` щелчок языком, ``P!`` хлопок губами; ``>`` — акцент.
GROOVES: Mapping[str, Groove] = MappingProxyType({
    # хип-хоп: строка рэпа — ровно такт (замер 26.12: 93 % строк робота влезают в такт на 90 ударах и 46 % на 120)
    "groove": Groove(
        90.0, (43, 41, 45),
        ("B> . . B | Pf> . . B | . . B . | Pf> . . .", "B> . . B | Pf> . B . | . B B . | Pf> . . K",
         "B> . . B | Pf> . . B | . . B . | Pf> . . .", "B> . B . | Pf> . . B | . B . K | Pf> . B B"),
        "t . t . | t . t . | t . t t | t . tss .",
        ((0, "minor"), (0, "minor"), (8, "major"), (10, "major")),
        (((0, 3, 0), (3, 3, 0), (7, 2, 12), (10, 4, 7)), ((0, 5, 0), (7, 2, 0), (10, 2, 0), (12, 2, 7), (14, 2, 12)),
         ((0, 2, 0), (3, 2, 0), (6, 1, 0), (7, 2, 12), (10, 3, 0), (14, 2, 7))),
        (((0, 2, 12), (3, 2, 15), (6, 2, 17), (8, 3, 19), (12, 2, 17), (14, 2, 15), (16, 3, 12), (20, 2, 10),
          (22, 1, 12), (24, 5, 12)),
         ((0, 3, 19), (4, 2, 17), (6, 2, 15), (8, 4, 12), (14, 2, 15), (16, 3, 17), (20, 2, 15), (22, 2, 12),
          (24, 5, 10))),
        growl=True,
    ),
    # хаус: «бутсы и кошки»
    "house": Groove(
        124.0, (45, 43),
        ("B> . t . | Pf> . t . | B> . t . | Pf> . t .", "B> . t . | Pf> . t B | . B t . | Pf> . t t"),
        ". . tss . | . . tss . | . . tss . | . . tss .",
        ((0, "minor"), (8, "major"), (3, "major"), (10, "major")),
        (((2, 2, 0), (6, 2, 0), (10, 2, 0), (13, 1, 0), (14, 2, 7)), ((0, 2, 0), (3, 2, 0), (6, 2, 12), (10, 2, 0),
                                                                      (14, 2, 12))),
        (((0, 2, 12), (3, 2, 15), (6, 2, 19), (8, 2, 17), (11, 2, 15), (14, 2, 12), (16, 2, 15), (19, 2, 17),
          (22, 2, 19), (24, 2, 17), (27, 2, 15), (30, 2, 10)),
         ((2, 2, 19), (6, 2, 19), (10, 2, 17), (14, 2, 15), (18, 2, 17), (22, 2, 17), (26, 2, 15), (30, 2, 12))),
    ),
    # драм-н-бейс
    "fast": Groove(
        170.0, (41, 43),
        ("B> . . . | Pf> . . . | . . B . | Pf> . . .", "B> . . . | Pf> . . K | . K B . | Pf> . . ."),
        "t . t . | t . t . | t . t . | t . t t",
        ((0, "minor"), (0, "minor"), (8, "major"), (10, "major")),
        (((0, 6, 0), (6, 4, 0), (10, 5, 7)), ((0, 4, 0), (6, 4, 12), (10, 6, 0))),
        (((0, 6, 19), (6, 6, 22), (12, 4, 24), (16, 6, 22), (22, 6, 19), (28, 4, 17)),
         ((0, 4, 12), (6, 4, 15), (12, 4, 17), (16, 6, 19), (24, 8, 15))),
        growl=True,
    ),
})

#: Сбивка перед «всем сразу»: удары без баса — скретч, щелчки, хлопки губами, малый на вдохе; второй такт кончается
#: дробью.
SOLOS: Tuple[Tuple[str, str], ...] = (
    ("K t K t | ^K . K t | K t K K | ^K . ! !", "! . P! . | ! ! P! P! | K t K t | Pf Pf Pf> Pf>"),
    ("! . ! P! | . ! P! . | ^K . ^K t | ^K . K t", "K t K t | K K ^K . | B B Pf . | Pf Pf Pf> Pf>"),
    ("B B K . | B B ^K . | ! P! ! P! | ^K . . .", "B . Pf B | . B Pf . | K t K t | Pf Pf Pf> Pf>"),
)
#: Последний такт куска: та же бочка и дробь малым на последней доле.
FILL = "B> . . B | Pf> . . B | . . B . | Pf . Pf> Pf>"
_CHORDS: Mapping[str, Tuple[int, int, int]] = {"minor": (0, 3, 7), "major": (0, 4, 7)}

#: Номер по кускам и сколько в куске половинок (:func:`_half`): слои по одному, сбивка, всё сразу. Просят недолго —
#: куски вдвое короче.
_OPENING = (("kit", 2), ("hats", 2), ("bass", 2), ("pads", 2), ("solo", 2), ("full", 4))
_BRIEF = tuple((kind, count // 2) for kind, count in _OPENING)
#: Чем номер продолжают под названный срок: передышка на ударах с басом, сбивка, снова всё.
_MORE = (("strip", 2), ("solo", 2), ("full", 4))
#: Кусок → что в нём звучит кроме ударов. ``rap`` и ``rap_pads`` — половины петли под рэп.
_LAYERS: Mapping[str, FrozenSet[str]] = {
    "kit": frozenset(), "solo": frozenset(), "strip": frozenset(("bass",)), "hats": frozenset(("hats",)),
    "bass": frozenset(("hats", "bass")), "pads": frozenset(("hats", "bass", "pads")),
    "full": frozenset(("hats", "bass", "pads", "riff")),
    "rap": frozenset(("hats", "bass")), "rap_pads": frozenset(("hats", "bass", "pads")),
}
#: Куски, которые кончаются дробью (:data:`FILL`).
_FILLED: FrozenSet[str] = frozenset(("pads", "strip", "full", "rap", "rap_pads"))
#: Сколько звучит номер, если срока не назвали, секунд.
ROUTINE_SECONDS = 40.0
#: Такт короче — половинка куска из двух тактов, а не из одного: слой должен успеть прозвучать.
SHORT_BAR_SECONDS = 1.6
#: Петля под рэп, тактов.
LOOP_BARS = 16
#: Удары и тарелочки, дБ: битбокс здесь ведёт, а не аккомпанирует. Пока он один — громче, а сбивка из тихих звуков —
#: громче всего.
_BEAT_USUAL_DB = (2.0, -3.0)
_BEAT_DB: Mapping[str, Tuple[float, float]] = {"kit": (5.0, -3.0), "hats": (4.0, -2.0), "bass": (3.0, -3.0),
                                               "solo": (7.0, -3.0)}
#: Подпевки; под рэпом — тише: слова важнее.
_PADS_DB: Mapping[str, float] = {"rap_pads": -13.0}
_PADS_USUAL_DB = -8.0
#: Удар → громче на столько дБ: ниже и выше 150 Гц. У движка бочка тише малого на 10 дБ даже в самом низу: в хоре это не
#: мешает, а битбокс без бочки — не битбокс. Удар без акцента тише ещё на :data:`GHOST_DB`.
HITS_DB: Mapping[str, HitGain] = MappingProxyType({
    "B": (13.0, 9.0), "P!": (6.0, 12.0), "Pf": (-7.0, 0.0), "K": (-5.0, 4.0), "^K": (-4.0, 5.0), "!": (-10.0, -1.0),
    "t": (-12.0, 0.0), "tss": (-12.0, 0.0), "kch": (-12.0, 0.0),
})
GHOST_DB = -3.0


@dataclass(frozen=True)
class _Set:
    """Что выбрал случай: стиль, тоника, бас, риффы и сбивки по очереди; ``song`` — темп и аккорды по тактам."""

    groove: Groove
    root: int
    bass: Tuple[Hit, ...]
    riffs: Tuple[Tuple[Hit, ...], ...]
    solos: Tuple[Tuple[str, str], ...]
    song: ChoirSong


def _groove(style: str) -> Groove:
    known = GROOVES.get(style)
    if known is None:
        raise ValueError(f"стиля битбокса {style!r} нет, есть {', '.join(GROOVES)}")
    return known


def chosen_set(style: str, seed: int, bars: int) -> _Set:
    groove, chance = _groove(style), random.Random(seed)
    root, bass = chance.choice(groove.roots), chance.choice(groove.bass)
    riffs, solos = (tuple(chance.sample(options, len(options))) for options in (groove.riffs, SOLOS))
    chords = []
    for bar in range(bars):
        step, mood = groove.chords[bar % len(groove.chords)]
        chords.append((bar * PER_BAR, PER_BAR, tuple((root + step + tone) % 12 for tone in _CHORDS[mood])))
    return _Set(groove, root, bass, riffs, solos,
                ChoirSong(groove.bpm, PER_BAR, root % 12, "minor", (), chords=tuple(chords)))


# ── Голоса ──────────────────────────────────────────────────────────────────────────────────────────────────────

def _bass(chosen: _Set, first: int, bars: int) -> List[Note]:
    """Бас от основного тона аккорда каждого такта; аккорд выше тоники больше чем на тритон — октавой ниже."""
    out: List[Note] = []
    for bar in range(first, first + bars):
        step, _mood = chosen.groove.chords[bar % len(chosen.groove.chords)]
        low = chosen.root + step - (12 if step > 6 else 0)
        out += [(low + up, bar * PER_BAR + at * STEP, size * STEP) for at, size, up in chosen.bass]
    return out


def _low_voices(chosen: _Set, kind: str, first: int, bars: int) -> List[Voice]:
    """Бас, а во «всём сразу» — ещё и рык: тот же бас через перегруз."""
    low = _bass(chosen, first, bars)
    sung: List[SungNote] = [(*note, DA if note[2] <= STEP else DUM) for note in low]
    out = [sung_voice(chosen.song, f"bass{first}", "male", sung, ("bass", 0.0, 0.0, 0.05), vibrato=0.0)]
    if kind == "full" and chosen.groove.growl:
        out.append(sung_voice(chosen.song, f"growl{first}", "male", riff_words(low), ("amp", -7.0, 0.0, 0.1),
                              vibrato=0.0))
    return out


def _pad_voices(chosen: _Set, kind: str, first: int, bars: int) -> List[Voice]:
    """Подпевки: два голоса держат ближайшие звуки аккордов."""
    level = _PADS_DB.get(kind, _PADS_USUAL_DB)
    return [sung_voice(chosen.song, f"pad_{body}{first}", body,
                       pads(chosen.song, first * PER_BAR, (first + bars) * PER_BAR, body, OOH, near),
                       ("voices", level, side, 0.3))
            for body, near, side in (("female", 65, 0.5), ("male", 57, -0.5))]


def _riff_voices(chosen: _Set, riff: Sequence[Hit], first: int, high: bool) -> List[Voice]:
    """Рифф; ``high`` — ещё и октавой выше."""
    notes = [(chosen.root + up, first * PER_BAR + at * STEP, size * STEP) for at, size, up in riff]
    rows = [("riff", "female", 12, ("lead", 0.0, 0.0, 0.15))]
    if high:
        rows.append(("top", "child", 24, ("voices", -4.0, 0.45, 0.2)))
    return [sung_voice(chosen.song, f"{name}{first}", body, scat_words(sung_by(body, notes, near)), place)
            for name, body, near, place in rows]


def _shout(chosen: _Set, first: int) -> List[Voice]:
    """«Hey» на первую долю «всего сразу»: прима и квинта аккорда."""
    root, _third, fifth = chosen.song.chords[first][2]
    return [sung_voice(chosen.song, f"hey_{body}{first}", body, [(low + tone, first * PER_BAR, 0.75, HEY)],
                       ("voices", -2.0, side, 0.3))
            for body, low, tone, side in (("female", 60, root, -0.35), ("child", 72, fifth, 0.35))]


def _voices(chosen: _Set, kind: str, first: int, bars: int, turn: int) -> List[Voice]:
    """Голоса одного куска; ``turn`` — который он по счёту среди таких же."""
    layers = _LAYERS[kind]
    out: List[Voice] = _shout(chosen, first) if kind == "full" else []
    for at in range(first, first + bars, CHUNK):
        size = min(CHUNK, first + bars - at)
        if "bass" in layers:
            out += _low_voices(chosen, kind, at, size)
        if "pads" in layers:
            out += _pad_voices(chosen, kind, at, size)
        if "riff" in layers:
            out += _riff_voices(chosen, chosen.riffs[turn % len(chosen.riffs)], at, at >= first + bars / 2)
    return out


# ── Удары ───────────────────────────────────────────────────────────────────────────────────────────────────────

def _bar_patterns(chosen: _Set, kind: str, bar: int, last: bool, turn: int) -> List[Tuple[str, str]]:
    """Рисунки такта ``bar`` куска: удары и тарелочки; ``last`` — такт последний."""
    if kind == "solo":  # сбивки идут по кругу, последний такт — с дробью
        return [("kit", chosen.solos[(turn + bar) % len(chosen.solos)][last])]
    rows = [("kit", FILL if last and kind in _FILLED else chosen.groove.kit[bar % len(chosen.groove.kit)])]
    return rows + [("hats", chosen.groove.hats)] * ("hats" in _LAYERS[kind])


def hit_gains(row: str) -> Tuple[HitGain, ...]:
    """Громкость каждого шага рисунка (:data:`HITS_DB`); в паузе звучит хвост прошлого удара — и громкость его."""
    out: List[HitGain] = []
    for sign in row.split():
        low, rest = HITS_DB.get(sign.rstrip(">"), (0.0, 0.0))
        ghost = 0.0 if sign.endswith(">") else GHOST_DB
        held = sign.rstrip(">") not in HITS_DB and out
        out.append(out[-1] if held else (low + ghost, rest + ghost))
    return tuple(out)


def _beat(chosen: _Set, lane: str, bar: int, pattern: str) -> Beat:
    row, steps = fitted(pattern, chosen.song)
    return Beat(lane, bar, row, steps, hit_gains(row))


def _beats(chosen: _Set, kind: str, first: int, bars: int, turn: int) -> List[Beat]:
    return [_beat(chosen, lane, first + bar, pattern)
            for bar in range(bars) for lane, pattern in _bar_patterns(chosen, kind, bar, bar == bars - 1, turn)]


# ── Номер и петля ───────────────────────────────────────────────────────────────────────────────────────────────

Stage = Tuple[str, int]  # (кусок, тактов)


def _half(groove: Groove) -> int:
    """Тактов в половинке куска."""
    return 1 if PER_BAR * 60.0 / groove.bpm >= SHORT_BAR_SECONDS else 2


def stages(style: str, seconds: float = ROUTINE_SECONDS) -> List[Stage]:
    """Куски номера под срок: из коротких и полных с продолжениями — те, что ближе всего к нему."""
    groove = _groove(style)
    half = _half(groove)
    half_s = half * PER_BAR * 60.0 / groove.bpm
    brief, opening, more = (sum(count for _kind, count in rows) * half_s for rows in (_BRIEF, _OPENING, _MORE))
    if seconds < (brief + opening) / 2:
        rows = _BRIEF
    else:
        rows = (*_OPENING, *_MORE * max(0, round((seconds - opening) / more)))
    return [(kind, count * half) for kind, count in rows]


def laid(chosen: _Set, rows: Sequence[Stage]) -> Tuple[List[Voice], List[Beat], List[Tuple[int, float, float]]]:
    voices: List[Voice] = []
    beats: List[Beat] = []
    levels: List[Tuple[int, float, float]] = []
    first = 0
    for index, (kind, bars) in enumerate(rows):
        turn = [name for name, _bars in rows[:index]].count(kind)
        voices += _voices(chosen, kind, first, bars, turn)
        beats += _beats(chosen, kind, first, bars, turn)
        levels.append((first, *_BEAT_DB.get(kind, _BEAT_USUAL_DB)))
        first += bars
    return voices, beats, levels


def routine(style: str = "groove", seconds: float = ROUTINE_SECONDS, seed: int = 0) -> ChoirPlan:
    """Номер битбоксера: около ``seconds`` секунд и выкрик под конец. То же зерно — тот же номер."""
    rows = stages(style, seconds)
    bars = sum(count for _kind, count in rows)
    chosen = chosen_set(style, seed, bars)
    return finished(chosen.song, bars, *laid(chosen, rows), STYLES["band"])


def rap_loop(style: str = "groove", seed: int = 0, bars: int = LOOP_BARS) -> ChoirPlan:
    """Петля под рэп: ``bars`` тактов, последний ведёт в первый. Вторая половина — с подпевками."""
    chosen = chosen_set(style, seed, bars)
    voices, beats, levels = laid(chosen, (("rap", bars // 2), ("rap_pads", bars - bars // 2)))
    return ChoirPlan(chosen.song, bars, tuple(voices), tuple(beats), tuple(levels))


__all__ = ["GHOST_DB", "GROOVES", "Groove", "HITS_DB", "LOOP_BARS", "PER_BAR", "ROUTINE_SECONDS", "SOLOS", "Stage",
           "chosen_set", "hit_gains", "laid", "rap_loop", "routine", "stages"]
