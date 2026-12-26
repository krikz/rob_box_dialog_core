"""Готовый текст хором (rob_box_project#5542): рэп или стих, который робот только что читал, поётся слово в слово.

«Хором спой эту песню» посреди рэпа пело прошлую песню. Модель чужие строки в размер укладывает плохо: «Шифу держит
плату, я держу провода» становилось «Шифу держит плату рук, я держу проводов штук». Ритм неровным строкам находит
:mod:`.verse`, поэтому стих поётся как есть, а модель только ставит ударения и называет песню. Рассказ — не стих: его
она перекладывает (:func:`.song_words.write_song`).
"""

from __future__ import annotations

import re
from dataclasses import replace
from typing import Any, List, Mapping, Optional, Sequence, Tuple

from .new_song import SongText
from .song_words import (LINES, MOODS, PACES, VOWELS, Ask, AskAll, clean_line, rhyme_cost, stress_request, stressed,
                         write_song)
from .verse import STRESS_MARK

#: Слогов в строке: короче — обрывок, длиннее не влезет в два такта, и строка поётся двумя.
SHORTEST, LONGEST = 3, 14
#: Большинство строк длиннее — все поются половинами: в два такта такая входит скороговоркой.
WIDE = 12
#: Строки в среднем длиннее — плясовой темп им не годится: слов не разобрать.
DENSE = 10
#: Строк во втором куплете — не больше двух четверостиший.
SECOND_LINES = 2 * LINES
#: Стих — если рифму по соседству нашла хотя бы такая доля строк.
RHYMED = 0.5
#: Цена, с которой :func:`.song_words.rhyme_cost` рифмы не слышит.
_NO_RHYME = 3.0
#: После этих знаков строку рвать не жалко.
_PAUSES = ",.!?:;…—–"

_LOOK_SYSTEM = """\
Вот слова песни, её споёт хор. Дай ей название — два-четыре слова из неё самой — и выбери, как петь. mood: major — \
весёлая, праздничная, дерзкая; minor — грустная, грозная, таинственная. pace: slow — колыбельная и лирика, medium — \
обычная песня, fast — плясовая. Ответ — JSON {"title":"…","mood":"…","pace":"…"}."""
_LOOK_SCHEMA: Mapping[str, Any] = {
    "type": "object", "additionalProperties": False, "required": ["title", "mood", "pace"],
    "properties": {"title": {"type": "string", "maxLength": 40}, "mood": {"type": "string", "enum": list(MOODS)},
                   "pace": {"type": "string", "enum": list(PACES)}}}


def sing_given(ask: AskAll, said: str, given: str) -> Optional[SongText]:
    """Песня из текста ``given``; ``said`` — просьба. ``None`` — не стих, и модель его не переложила."""
    text = verses_of(given)
    if text is None:
        return write_song(ask, said, given=given)
    marks, look = ask([stress_request(text), _look_request(text)])
    return _looked(stressed(text, marks), look)


def verses_of(given: str) -> Optional[SongText]:
    """Стих по строкам; длинные строки поются половинами. Не стих — ``None``."""
    read = [line.strip() for line in given.splitlines() if _syllables(line) >= SHORTEST]
    wide = 2 * sum(_syllables(line) > WIDE for line in read) > len(read)
    lines = [half for line in read for half in _halves(line)] if wide else read
    if len(lines) < LINES or not _rhymed(read if len(read) >= LINES else lines):
        return None
    text = SongText(*(_sung(part, wide) for part in _parts(lines)))
    return None if any(_syllables(line) > LONGEST for line in text.lines) else text


def _parts(lines: List[str]) -> Tuple[List[str], List[str], List[str]]:
    """Куплет, припев, второй куплет: последнее четверостишие — припев, первое — куплет, следующие — второй, а нет их —
    снова первый. Повтор припева посередине уже поётся на своём месте."""
    chorus, rest = lines[-LINES:], lines[:-LINES]
    stanzas = [rest[at:at + LINES] for at in range(0, len(rest), LINES)]
    fresh = [line for stanza in stanzas if _plain(stanza) != _plain(chorus) for line in stanza]
    verse = fresh[:LINES] if len(fresh) >= LINES else lines[:LINES]
    middle = fresh[LINES:LINES + SECOND_LINES]
    return verse, chorus, middle[:len(middle) // 2 * 2] or verse


def _syllables(line: str) -> int:
    return sum(letter in VOWELS for letter in line.lower())


def _plain(lines: Sequence[str]) -> List[str]:
    return [word for line in lines for word in re.findall(r"\w+", line.lower())]


def _sung(lines: Sequence[str], halved: bool) -> Tuple[str, ...]:
    """Строки куска для движка; среди коротких попалась та, что в два такта не влезает, — она поётся двумя."""
    whole = [[line] if halved or _syllables(line) <= LONGEST else _halves(line) for line in lines]
    return tuple(filter(None, (clean_line(row) for rows in whole for row in rows)))


def _halves(line: str) -> List[str]:
    """Строка пополам: ровнее всего, а при равных — там, где в ней пауза."""
    words = line.split()
    cuts = [(" ".join(words[:at]), " ".join(words[at:])) for at in range(1, len(words))]
    return list(min(cuts, key=_cut_cost)) if cuts else [line]


def _cut_cost(cut: Tuple[str, str]) -> Tuple[int, bool]:
    left, right = cut
    return abs(_syllables(left) - _syllables(right)) // 3, not (left[-1] in _PAUSES or right[0] in _PAUSES)


def _rhymed(lines: Sequence[str]) -> bool:
    """Рифмуется ли строка с одной из двух соседних с каждой стороны — у половины строк."""
    def rhymes(index: int) -> bool:
        near = (at for at in range(index - 2, index + 3) if at != index and 0 <= at < len(lines))
        return any(rhyme_cost(lines[index], lines[at]) < _NO_RHYME for at in near)

    return sum(map(rhymes, range(len(lines)))) >= RHYMED * len(lines)


def _look_request(text: SongText) -> Ask:
    words = "\n".join((*text.verse, *text.second, *text.chorus))
    return Ask(_LOOK_SYSTEM, words.replace(STRESS_MARK, ""), _LOOK_SCHEMA)


def _looked(text: SongText, answer: Optional[Mapping[str, Any]]) -> SongText:
    """Песня с названием, ладом и темпом из ответа; не ответила — мажор, средний темп, а названия нет."""
    mood, pace = (answer or {}).get("mood"), (answer or {}).get("pace")
    dense = sum(map(_syllables, text.lines)) > DENSE * len(text.lines)
    title = clean_line((answer or {}).get("title") or "").replace(STRESS_MARK, "").strip(" .,")
    return replace(text, title=title, mood=mood if mood in MOODS else text.mood,
                   pace=pace if pace in PACES and not (dense and pace == "fast") else text.pace)


__all__ = ["DENSE", "LONGEST", "RHYMED", "SECOND_LINES", "SHORTEST", "WIDE", "sing_given", "verses_of"]
