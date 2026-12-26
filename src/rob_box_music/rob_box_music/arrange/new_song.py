"""Новая песня для хора (rob_box_project#5542): слова → форма, которую поёт :func:`choir_form.sing_form`.

Слова приходят готовыми, слоги с ударениями — от движка голоса, случай — из зерна. Обычный порядок: вступление,
куплет, припев, второй куплет на мелодию первого, припев на тон выше; под названный срок порядок и темп выбирает
:func:`choir_form.laid_out`. Ритм строк ищет :mod:`verse`, мелодию — :mod:`tune`, гармония — из :data:`_CHORDS`.
"""

from __future__ import annotations

import random
from dataclasses import dataclass, replace
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

from .choir import AAH, HEY, Note
from .choir_form import USUAL, Chord, Form, Part, laid_out, raised
from .tune import CHORUS, VERSE, Shape, SungLine, notes_of, semitones, triad, tune
from .verse import COMMON, STEP, line_steps, syllables_of

#: Ступени аккордов по тактам: лад → кусок → варианты на четыре строки. 0 — тоника, 4 — доминанта.
_CHORDS: Mapping[str, Mapping[str, Tuple[Tuple[int, ...], ...]]] = {
    "major": {
        "verse": ((0, 4, 5, 3, 0, 4, 3, 4), (0, 5, 3, 4, 0, 5, 1, 4), (0, 0, 5, 5, 3, 3, 4, 4),
                  (0, 0, 3, 0, 5, 3, 4, 4)),
        "chorus": ((0, 4, 5, 3, 0, 4, 4, 0), (3, 4, 0, 5, 3, 4, 0, 0), (0, 3, 4, 0, 5, 3, 4, 0),
                   (5, 3, 0, 4, 5, 3, 4, 0)),
    },
    "minor": {
        "verse": ((0, 5, 2, 6, 0, 5, 3, 4), (0, 3, 6, 2, 5, 3, 4, 4), (0, 0, 3, 3, 6, 6, 2, 4)),
        "chorus": ((0, 5, 2, 6, 0, 5, 4, 0), (3, 6, 2, 5, 3, 4, 0, 0), (5, 6, 0, 0, 5, 6, 0, 0)),
    },
}
#: Темп: быстрее самого быстрого слов не разобрать.
_BPM: Mapping[str, Tuple[int, int]] = {"slow": (82, 90), "medium": (94, 104), "fast": (110, 120)}
#: Последний припев выше на тон; самая высокая нота песни — выше женский голос кричит, и слов не слышно.
RAISE, _TOP = 2, 76
_INTRO_BARS = 2


@dataclass(frozen=True)
class SongText:
    """Слова новой песни построчно, с ударениями; ``mood`` — major или minor, ``pace`` — slow, medium или fast."""

    verse: Tuple[str, ...]
    chorus: Tuple[str, ...]
    second: Tuple[str, ...]
    mood: str = "major"
    pace: str = "medium"
    title: str = ""

    @property
    def lines(self) -> Tuple[str, ...]:
        """Все строки по одному разу: их слоги нужны :func:`new_form`."""
        return tuple(dict.fromkeys((*self.verse, *self.chorus, *self.second)))


def new_form(text: SongText, syllables: Mapping[str, Sequence[Mapping[str, Any]]], seed: int,
             seconds: Optional[float] = None) -> Form:
    """Песня целиком; ``syllables`` — ответ движка на каждую строку. То же зерно — те же ноты при любом сроке."""
    chance = random.Random(seed)
    chords = {kind: chance.choice(options) for kind, options in _CHORDS[text.mood].items()}
    verse = _sung_lines(text.verse, syllables, chords["verse"], chance)
    chorus = _sung_lines(text.chorus, syllables, chords["chorus"], chance)
    second = _sung_lines(text.second, syllables, chords["verse"], chance, like=[line.steps for line in verse])
    verse_tune = tune(verse, VERSE, chance)
    chorus_tune = tune(chorus, CHORUS, chance)
    kept = [dict(zip(line.steps, row)) for line, row in zip(verse, verse_tune)]
    second_tune = tune(second, VERSE, chance, [kept[at % len(kept)] for at in range(len(second))])
    top = max(semitones(degree, 0, text.mood) for row in chorus_tune for degree in row)
    tonic = _TOP - RAISE - top
    low, high = _BPM[text.pace]

    def part(kind: str, lines: Sequence[SungLine], rows: Sequence[Sequence[int]], solo: str = "male") -> Part:
        return _part(kind, lines, notes_of(lines, rows, tonic, text.mood), tonic, text.mood, solo)

    order, intro, bpm = USUAL, _INTRO_BARS, float(chance.randint(low, high))
    if seconds:
        order, intro, bpm = laid_out(seconds, (low, high), COMMON.per_bar)
    parts = pieces(part("quiet", verse, verse_tune), part("quiet", verse[:2], verse_tune[:2]),
                   part("build", second, second_tune, "female"), part("loud", chorus, chorus_tune),
                   part("loud", chorus[2:], chorus_tune[2:]))
    opening = Part("intro", intro, _chords(chords["verse"][:intro], tonic, text.mood))
    return Form(bpm, COMMON.per_bar, tonic + (RAISE if order[-1].startswith("raised") else 0), text.mood,
                (opening, *(parts[kind] for kind in order)), last=AAH if text.pace == "slow" else HEY, lyric=True)


def pieces(verse: Part, opening: Part, second: Part, chorus: Part, tag: Part) -> Dict[str, Part]:
    """Куски песни по именам из :data:`choir_form.ORDERS`; ``opening`` — начало куплета, ``tag`` — конец припева."""
    return {"verse": verse, "opening": opening, "second": second, "chorus": chorus, "tag": tag,
            "bridge": replace(chorus, kind="build", words=(), solo="female"),
            "raised": raised(chorus, RAISE), "raised tag": raised(tag, RAISE)}


def _sung_lines(lines: Sequence[str], syllables: Mapping[str, Sequence[Mapping[str, Any]]], chords: Sequence[int],
                chance: random.Random, like: Sequence[Sequence[int]] = ()) -> List[SungLine]:
    """Строки куска с ритмом: похожи на строки прошлого куплета, без него — на свою первую. Строк больше, чем в куплете
    (рэп, :mod:`.given_words`), — его гармония и напев идут по кругу."""
    out: List[SungLine] = []
    bars = COMMON.bars
    for index, line in enumerate(lines):
        sung = syllables_of(syllables[line])
        model = like[index % len(like)] if like else out[0].steps if out else ()
        steps = line_steps(sung, COMMON, chance, model, after=out[-1].steps if out else ())
        first = index * bars % len(chords)
        out.append(SungLine(sung, steps, tuple(chords[first:first + bars]), COMMON))
    return out


def _part(kind: str, lines: Sequence[SungLine], notes: Sequence[Note], tonic: int, mode: str, solo: str) -> Part:
    chords = [chord for line in lines for chord in line.chords]
    words = tuple(syllable.sound for line in lines for syllable in line.syllables)
    return Part(kind, len(chords), _chords(chords, tonic, mode), tuple(notes), words, solo)


def _chords(chords: Sequence[int], tonic: int, mode: str) -> Tuple[Chord, ...]:
    """Ступени по тактам → аккорды; одинаковые подряд не сливаются — бас отбивает каждый такт."""
    bar = COMMON.per_bar
    return tuple((index * bar, bar, tuple((tonic + tone) % 12 for tone in triad(chord, mode)))
                 for index, chord in enumerate(chords))


__all__ = ["RAISE", "SongText", "new_form", "pieces"]
