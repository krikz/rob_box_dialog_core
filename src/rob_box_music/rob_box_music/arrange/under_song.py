"""Новые слова на мелодию известной песни (rob_box_project#5542): «приглашение на день рождения под Still D.R.E.».

Мелодия, гармония и бас — из нот песни. Строка слов занимает в них два такта; ноты слишком мелкие или крупные — доли
растягиваются вдвое (:func:`_grids`). Слоги встают туда, где вступают ноты, и берут их высоту, а сама мелодия звучит
подголоском: по ней песню и узнают. Порядок кусков, срок и партии — как у песни, которую робот сочинил целиком.
"""

from __future__ import annotations

import math
import random
from dataclasses import dataclass, replace
from itertools import groupby
from typing import Any, List, Mapping, Optional, Sequence, Tuple

from .choir import AAH, HEY, ChoirSong, Note, Sound, moved
from .choir_form import USUAL, Chord, Form, Part, laid_out
from .choir_parts import lead_of, loud_runs
from .new_song import RAISE, SongText, pieces
from .tune import timed
from .verse import COMMON, STEP, Meter, line_steps, syllables_of

#: Строк в куске песни.
LINES = 4
#: Такт песни (долей в нём и в одном ударе) → сила восьмых. Два такта на две четверти — один на четыре.
_WEIGHTS: Mapping[Tuple[float, float], Tuple[float, ...]] = {
    (4.0, 1.0): COMMON.weights, (2.0, 1.0): COMMON.weights,
    (3.0, 1.0): (1.0, 0.05, 0.45, 0.05, 0.45, 0.05), (3.0, 1.5): (1.0, 0.05, 0.2, 0.85, 0.05, 0.2)}
#: Темп, в котором успевают слова: на четыре четверти и на три (там быстрее: удар — такт).
_TEMPO: Mapping[float, Tuple[float, float]] = {4.0: (76.0, 140.0), 3.0: (84.0, 190.0)}
#: Удобная строка: секунд и — не больше — разных нот подряд.
_LINE_SECONDS, _LINE_MOVES = 4.8, 10
#: Самая высокая нота припева и его середина; слова поют в пределах голоса — что вне его, уходит на октаву.
_TOP, _MIDDLE = 74, 68
_VOICE = (52, 78)
#: Насколько охотно слог встаёт на ноту мелодии и сколько нот на строку меньше всего: реже — не мелодия.
_ON_NOTE, _FEWEST = 1.4, 4
#: Насколько темп отходит от своего ради срока.
_TEMPO_PLAY = 0.08
#: Вступление — мелодия без слов: два такта, а если они короче стольких секунд — четыре.
_INTRO_SECONDS = 4.5


@dataclass(frozen=True)
class _Grid:
    """Как слова ложатся на песню: доли растянуты в ``scale`` раз, строка слов — размер ``line``."""

    scale: float
    line: Meter

    @property
    def size(self) -> float:
        """Долей в куске из четырёх строк."""
        return LINES * self.line.bars * self.line.per_bar


@dataclass(frozen=True)
class _Cut:
    """Кусок песни: мелодия, бас, аккорды. Доли — от его начала, затакт — раньше нуля."""

    lead: Tuple[Note, ...]
    bass: Tuple[Note, ...]
    chords: Tuple[Chord, ...]

    def lifted(self, step: int) -> "_Cut":
        """Тот же кусок на ``step`` полутонов выше."""
        chords = tuple((at, beats, tuple((tone + step) % 12 for tone in tones)) for at, beats, tones in self.chords)
        return _Cut(tuple(moved(self.lead, step)), tuple(moved(self.bass, step)), chords)

    def between(self, start: float, end: float) -> "_Cut":
        """Доли ``[start, end)``, счёт — от ``start``."""
        def inside(notes: Sequence[Note]) -> Tuple[Note, ...]:
            return tuple((midi, at - start, min(beats, end - at)) for midi, at, beats in notes if start <= at < end)

        chords = tuple((max(at, start) - start, min(at + beats, end) - max(at, start), tones)
                       for at, beats, tones in self.chords if at < end and at + beats > start)
        return _Cut(inside(self.lead), inside(self.bass), chords)


@dataclass(frozen=True)
class _Tune:
    """Песня, на которую лягут слова: темп, тоника, строка и мелодия куплета и припева."""

    bpm: float
    tonic: int
    line: Meter
    verse: _Cut
    chorus: _Cut


def carries(song: ChoirSong) -> bool:
    """Лягут ли на эту песню новые слова: размер простой, а в мелодии есть что петь."""
    return _tune_of(song) is not None


# ── Мелодия песни на сетке слов ─────────────────────────────────────────────────────────────────────────────────

def _tune_of(song: ChoirSong) -> Optional[_Tune]:
    weights = _WEIGHTS.get((song.per_bar, song.pulse))
    if weights is None or not song.melody:
        return None
    # Партии ведут мелодию по очереди — у каждой она с дырами, вся — в верхнем голосе песни.
    views = (_view(song, lead_of(parts), weights) for parts in (song, replace(song, lead=())))
    return min((view for view in views if view), key=_silent_bars, default=None)


def _view(song: ChoirSong, notes: Sequence[Note], weights: Tuple[float, ...]) -> Optional[_Tune]:
    """Песня с мелодией ``notes`` на самой удобной сетке; None — петь в мелодии нечего."""
    lead = _without_dips(notes)
    first = _first_beat(song, lead)
    if first is None:
        return None
    grid = min(_grids(weights), key=lambda view: _grid_cost(song, lead, view))
    verse, chorus = (_cut(song, lead, at, grid) for at in (first, _chorus_beat(song, lead, first, grid)))
    if min(len(verse.lead), len(chorus.lead)) < _FEWEST * LINES or len({note[0] for note in chorus.lead}) < 2:
        return None
    step = _lift(chorus.lead)
    verse, chorus = verse.lifted(step), chorus.lifted(step)
    low, high = _TEMPO[grid.line.per_bar]
    return _Tune(min(max(song.bpm * grid.scale, low), high), song.tonic + step, grid.line,
                 verse.lifted(_octave(verse.lead)), chorus)


def _silent_bars(tune: _Tune) -> int:
    """Сколько тактов куплета и припева мелодия молчит: слова в них пелись бы на одной ноте."""
    size = tune.line.per_bar
    return sum(not any(bar * size <= at < (bar + 1) * size for _midi, at, _beats in cut.lead)
               for cut in (tune.verse, tune.chorus) for bar in range(LINES * tune.line.bars))


def _grids(weights: Tuple[float, ...]) -> List[_Grid]:
    if len(weights) == len(COMMON.weights):
        return [_Grid(scale, Meter(weights, COMMON.bars)) for scale in (1.0, 0.5, 2.0)]
    return [_Grid(1.0, Meter(weights, bars)) for bars in (4, 2)]


def _grid_cost(song: ChoirSong, lead: Sequence[Note], grid: _Grid) -> float:
    """Насколько сетка неудобна: темп не свой, строка слишком короткая или длинная, нот больше, чем успеют слова."""
    own = song.bpm * grid.scale
    low, high = _TEMPO[grid.line.per_bar]
    bpm = min(max(own, low), high)
    beats = grid.line.bars * grid.line.per_bar
    length = max(at + beats for _midi, at, beats in lead) - lead[0][1]
    moves = sum(1 for _ in groupby(midi for midi, _at, _beats in lead)) * beats / (length * grid.scale)
    return (4.0 * math.log2(bpm / own) ** 2 + 0.5 * abs(math.log2(beats * 60 / bpm / _LINE_SECONDS))
            + 2.0 * max(0.0, math.log2(moves / _LINE_MOVES)))


def _without_dips(lead: Sequence[Note]) -> List[Note]:
    """Мелодия без коротких провалов вниз: рингтон вставляет в неё ноты баса."""
    out = []
    for index, note in enumerate(lead):
        near = [other[0] for other in (*lead[max(0, index - 1):index], *lead[index + 1:index + 2])]
        if near and note[2] <= 0.25 and note[0] <= min(near) - 5:
            continue
        out.append(note)
    return out


def _first_beat(song: ChoirSong, lead: Sequence[Note]) -> Optional[float]:
    """Доля такта, с которого мелодия поёт по-настоящему, а не берёт затакт. Где тема, известно — с неё: по ней и
    узнают песню."""
    for bar in range(song.theme_bar, song.bars):
        start = bar * song.per_bar
        notes = [note for note in lead if start <= note[1] < start + song.per_bar]
        if len(notes) >= 3 or sum(note[2] for note in notes) >= 0.4 * song.per_bar:
            return start
    return None


def _chorus_beat(song: ChoirSong, lead: Sequence[Note], first: float, grid: _Grid) -> float:
    """Откуда взять припев: первое громкое место дальше куплета, а нет его — сразу за куплетом или он сам."""
    size = grid.size / grid.scale
    end = song.bars * song.per_bar
    loud = [start * song.per_bar for start, _end in loud_runs(song, lead)]
    return next((at for at in (*loud, first + size) if first + size <= at <= end - size), first)


def _cut(song: ChoirSong, lead: Sequence[Note], first: float, grid: _Grid) -> _Cut:
    """Кусок в четыре строки с доли ``first``; песня короче — по кругу целым числом повторов."""
    size, scale = grid.size, grid.scale
    left = (song.bars * song.per_bar - first) * scale
    turns = 1
    while turns < size and size / turns > left + 1e-6:
        turns *= 2
    loop = size / turns
    last = first + loop / scale
    late = _late([at for _midi, at, _beats in lead if first <= at < last], STEP / scale)
    lead = [(midi, at - late, beats) for midi, at, beats in lead]

    def looped(notes: Sequence[Note]) -> List[Note]:
        once = [(midi, (at - first) * scale, min(beats, last - at) * scale)
                for midi, at, beats in notes if first <= at < last]
        return [(midi, at + turn * loop, beats) for turn in range(turns) for midi, at, beats in once]

    pickup = [(midi, (at - first) * scale, beats * scale) for midi, at, beats in lead
              if first - song.per_bar / 2 <= at < first]
    chords = [(max(at, first), min(at + beats, last), tones) for at, beats, tones in song.chords
              if at < last and at + beats > first]
    return _Cut(tuple(pickup + looped(lead)), tuple(looped(song.bass)), tuple(
        ((start - first) * scale + turn * loop, (end - start) * scale, tones)
        for turn in range(turns) for start, end, tones in chords))


def _late(starts: Sequence[float], step: float) -> float:
    """На сколько долей ноты отстали от сетки ``step``: рингтон теряет их на коротких паузах."""
    def on_grid(late: float) -> float:
        places = [((at - late) / step + 0.25) % 1.0 for at in starts]
        return sum(1.0 if abs(place - 0.25) < 0.05 else 0.5 * (abs(place - 0.75) < 0.05) for place in places)

    best = max(sorted({round(at % step, 4) for at in starts}), key=on_grid, default=0.0)
    return best if on_grid(best) > 1.3 * on_grid(0.0) else 0.0


def _lift(lead: Sequence[Note]) -> int:
    """На сколько полутонов сдвинуть песню, чтобы припев лёг в женский голос."""
    heights = sorted(midi for midi, _at, beats in lead for _ in range(max(1, round(beats / STEP))))
    top = heights[int(0.9 * (len(heights) - 1))]
    return round(min(_TOP - top, _MIDDLE - sum(heights) / len(heights)))


def _octave(lead: Sequence[Note]) -> int:
    """Сдвиг на октавы, с которым мелодия лежит в голосе: вся сразу, а не отдельными нотами."""
    def outside(step: int) -> float:
        return sum(beats for midi, _at, beats in lead if not _VOICE[0] <= midi + step <= _VOICE[1])

    return min((0, 12, -12, 24, -24, 36, -36), key=outside)


# ── Слова на мелодии ────────────────────────────────────────────────────────────────────────────────────────────

@dataclass(frozen=True)
class _Row:
    """Строка слов: слоги, их восьмые от начала строки и высоты."""

    words: Tuple[Sound, ...]
    steps: Tuple[int, ...]
    heights: Tuple[float, ...]


def _rows(lines: Sequence[str], syllables: Mapping[str, Sequence[Mapping[str, Any]]], cut: _Cut, line: Meter,
          chance: random.Random) -> List[_Row]:
    out: List[_Row] = []
    for number, text in enumerate(lines):
        start = number * line.steps
        sung = syllables_of(syllables[text])
        entries = [round(at / STEP) - start for _midi, at, _beats in cut.lead]
        steps = line_steps(sung, line, chance, entries, out[-1].steps if out else (), _ON_NOTE)
        heights = _in_voice([_height(cut.lead, (start + step) * STEP) for step in steps])
        out.append(_Row(tuple(syllable.sound for syllable in sung), steps, heights))
    return out


def _height(lead: Sequence[Note], at: float) -> float:
    """Высота мелодии на восьмой ``at``: нота, которая звучит в ней дольше всех, в паузе — прошлая."""
    def shared(note: Note) -> float:
        return min(note[1] + note[2], at + STEP) - max(note[1], at)

    best = max(lead, key=shared)
    if shared(best) > 0:
        return best[0]
    return next((note[0] for note in reversed(lead) if note[1] <= at), lead[0][0])


def _in_voice(heights: Sequence[float]) -> Tuple[float, ...]:
    """Высоты в пределах голоса и без скачков больше октавы: такая нота — в другой октаве."""
    out: List[float] = []
    for height in heights:
        near = [height + 12 * turn for turn in range(-5, 6) if _VOICE[0] <= height + 12 * turn <= _VOICE[1]]
        out.append(min(near, key=lambda midi: (bool(out) and abs(midi - out[-1]) > 12, abs(midi - height))))
    return tuple(out)


def _part(kind: str, rows: Sequence[_Row], cut: _Cut, line: Meter, first: int = 0, solo: str = "male") -> Part:
    """Кусок из строк ``rows``; ``first`` — какой строкой куска ``cut`` он начинается."""
    beats = line.bars * line.per_bar
    under = cut.between(first * beats, (first + len(rows)) * beats)
    melody = timed([tuple(zip(row.steps, row.heights)) for row in rows], line.steps)
    words = tuple(word for row in rows for word in row.words)
    return Part(kind, len(rows) * line.bars, under.chords, tuple(melody), words, solo, bass=under.bass, tune=under.lead)


def under_form(text: SongText, syllables: Mapping[str, Sequence[Mapping[str, Any]]], seed: int, song: ChoirSong,
               seconds: Optional[float] = None) -> Form:
    """Новые слова ``text`` на мелодию ``song``; песня должна их нести (:func:`carries`)."""
    tune = _tune_of(song)
    if tune is None:
        raise ValueError("на эту мелодию слова не ложатся")
    chance, line, bpm = random.Random(seed), tune.line, tune.bpm
    verse = _rows(text.verse, syllables, tune.verse, line, chance)
    chorus = _rows(text.chorus, syllables, tune.chorus, line, chance)
    second = _rows(text.second, syllables, tune.verse, line, chance)
    order, intro = USUAL, 2 if 2 * line.per_bar * 60 / bpm >= _INTRO_SECONDS else 4
    if seconds:
        order, intro, bpm = laid_out(seconds, (bpm * (1 - _TEMPO_PLAY), bpm * (1 + _TEMPO_PLAY)), line.per_bar,
                                     LINES * line.bars)
    parts = pieces(_part("quiet", verse, tune.verse, line), _part("quiet", verse[:2], tune.verse, line),
                   _part("build", second, tune.verse, line, solo="female"), _part("loud", chorus, tune.chorus, line),
                   _part("loud", chorus[2:], tune.chorus, line, first=2))
    parts["bridge"] = replace(parts["bridge"], melody=tune.chorus.lead, tune=())
    hook = tune.chorus.between(0.0, intro * line.per_bar)
    opening = Part("intro", intro, hook.chords, hook.lead, bass=hook.bass)
    return Form(bpm, line.per_bar, tune.tonic + (RAISE if order[-1].startswith("raised") else 0), song.mode,
                (opening, *(parts[kind] for kind in order)), pulse=song.pulse,
                last=AAH if text.pace == "slow" else HEY, lyric=True)


__all__ = ["LINES", "carries", "under_form"]
