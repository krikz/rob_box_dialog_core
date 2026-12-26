"""Слова партитуры голосами хора (rob_box_project#5542): слоги под нотами → звуки движка на нотах солиста.

В вокальной партитуре слово поделено на слоги, «Si-lent night», а движок читает его по словарю и только целиком: порознь
«si» и «lent» — «си лент». Здесь слова собраны, прочитаны движком и разложены обратно: слогов у слова столько, сколько нот
дал ему автор, а нота без слога тянет гласную прежнего. Поются английские слова: словарь у движка английский, другой
язык он прочёл бы чужими звуками.
"""

from __future__ import annotations

import json
from dataclasses import replace
from typing import Any, Callable, Dict, List, Mapping, Sequence, Tuple

from ..lyrics import language, words_of
from .choir import ChoirSong, Note, Sound

Syllable = Mapping[str, Any]
#: Строка → её слоги, как их читает движок (``chimera syllables``).
Spell = Callable[[str], Sequence[Syllable]]

#: Метка между словами: по ней видно, где кончилось каждое, даже если движок в нём ничего не прочёл («hmm»).
MARK = "zuzu"
#: Нота продолжает слог, если вступает не позже стольких долей после прошлой: дальше — вдох и новый голос.
HELD_BEATS = 0.25
#: Что остаётся от гласной слога, который автор спел вместе с соседним: «our», «pow'r» на одной ноте.
_LEFT: Mapping[str, str] = {"ɝ": "ɹ", "ɚ": "ɹ"}
#: Безударные гласные, которые уходят первыми: «heav'n», «ev'ry».
_WEAK = ("ə", "ɚ", "ɝ", "ɪ", "i")
#: Дифтонг тянется на первом звуке, второй — на последней ноте слога.
_HELD: Mapping[str, str] = {"aɪ": "a", "aʊ": "a", "ɔɪ": "ɔ", "eɪ": "e", "oʊ": "o"}

#: Слово: как его пишет словарь и доли, на которых автор поставил его слоги.
Word = Tuple[str, Tuple[float, ...]]


def worded(song: ChoirSong, spell: Spell) -> ChoirSong:
    """Песня, в которой у нот солиста есть слова партитуры; слов нет или они не английские — она же."""
    verses = [words for words in map(words_of, song.lyrics) if language([letters for letters, _beats in words])]
    if not verses:
        return song
    read = _read(sorted({letters for words in verses for letters, _beats in words if letters}), spell)
    return replace(song, words=tuple(tuple(_on_notes(song.lead, words, read)) for words in verses))


def _read(words: Sequence[str], spell: Spell) -> Dict[str, List[Syllable]]:
    """Слово → его слоги. Все слова читаются разом, между ними метка."""
    read: List[List[Syllable]] = []
    word: List[Syllable] = []
    start = 0
    for syllable in spell(" ".join(f"{one} {MARK}" for one in words)):
        word.append(syllable)
        if syllable["wordEnd"]:
            if "".join(part["text"] for part in word[start:]) == MARK:
                read.append(word[:start])
                word = []
            start = len(word)
    return dict(zip(words, read))


def _on_notes(lead: Sequence[Note], words: Sequence[Word], read: Mapping[str, Sequence[Syllable]]
              ) -> List[Tuple[float, Sound]]:
    """Звук на каждой ноте, где солист поёт слово: на ноте слога — сам слог, на нотах распева — его гласная."""
    out: List[Tuple[float, Sound]] = []
    entries = sorted(at for _letters, beats in words for at in beats) + [float("inf")]
    for letters, beats in words:
        for at, syllable in zip(beats, _fitted(read.get(letters, ()), len(beats))):
            until = next(entry for entry in entries if entry > at)
            notes = _held_notes(lead, at, until)
            out += [(spot, Sound(part["text"], raw=json.dumps(part, ensure_ascii=False)))
                    for spot, part in zip(notes, _stretched(syllable, len(notes)))]
    return out


def _held_notes(lead: Sequence[Note], first: float, until: float) -> List[float]:
    """Доли нот одного слога: от своей до следующего слога, пока голос не прервался."""
    out: List[float] = []
    end = first
    for _midi, at, beats in lead:
        if first <= at < until and at <= end + HELD_BEATS:
            out.append(round(at, 4))
            end = at + beats
    return out


def _fitted(syllables: Sequence[Syllable], count: int) -> List[Syllable]:
    """Ровно ``count`` слогов слова: лишний слабый сливается с прежним, недостающий — та же гласная ещё раз."""
    out = list(syllables)
    while len(out) > count:
        out = _merged(out)
    return out[:-1] + _stretched(out[-1], count - len(out) + 1) if out else []


def _merged(syllables: Sequence[Syllable]) -> List[Syllable]:
    """На слог меньше: от самого слабого остаются согласные, они уходят в конец прежнего."""
    def weight(at: int) -> Tuple[int, int]:
        vowel = syllables[at]["nucleus"]
        return int(vowel["stress"] > 0), _WEAK.index(vowel["ipa"]) if vowel["ipa"] in _WEAK else len(_WEAK)

    at = min(range(1, len(syllables)), key=weight)
    before, weak = syllables[at - 1], syllables[at]
    rest = _LEFT.get(weak["nucleus"]["ipa"])
    coda = [*before["coda"], *weak["onset"], *([{"ipa": rest, "stress": 0}] if rest else []), *weak["coda"]]
    joined = {**before, "text": before["text"] + weak["text"], "coda": coda, "wordEnd": weak["wordEnd"]}
    return [*syllables[:at - 1], joined, *syllables[at + 1:]]


def _stretched(syllable: Syllable, count: int) -> List[Syllable]:
    """Слог на ``count`` нотах: согласные начала — на первой, конца — на последней, между ними гласная."""
    if count < 2:
        return [syllable] * count
    vowel = syllable["nucleus"]
    held = {**vowel, "ipa": _HELD.get(vowel["ipa"], vowel["ipa"])}
    first = {**syllable, "nucleus": held, "coda": [], "wordEnd": False}
    middle = {**first, "text": "-", "onset": []}
    return [first, *[middle] * (count - 2), {**syllable, "text": "-", "onset": []}]


__all__ = ["MARK", "Spell", "worded"]
