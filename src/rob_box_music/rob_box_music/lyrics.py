"""Слова под нотами партитуры (rob_box_project#5542): из слогов — слова, как их пишет словарь, и язык.

Хор поёт слова, которые умеет прочесть движок голоса, а у него словарь английский. Поэтому язык нужен дважды: индексу
партитур (``works.score_index_row``) — искать песню со словами, и раскладке (``arrange.score_words``) — петь ли их.
"""

from __future__ import annotations

import re
import unicodedata
from typing import Any, Iterable, List, Mapping, Sequence, Tuple

from .material import ScoreMaterial

ENGLISH = "en"
#: Слова, по которым английский текст видно сразу; в других языках их почти нет.
ENGLISH_WORDS = frozenset((
    "the", "and", "of", "you", "is", "my", "that", "with", "your", "all", "we", "are", "this", "but", "not", "what", "have",
    "will", "love", "when", "his", "her", "from", "was", "they", "our", "shall", "there", "i'm", "don't", "it's", "thy",
    "thee", "lord", "oh", "night", "day", "come"))
#: Их доля в английском тексте. Замер 26.12 на 17 843 партитурах со словами: у трёх из четырёх английских — от 0,19, у
#: остальных языков больше этой — у 133 из 9 794, и среди них половина тоже английские.
ENGLISH_SHARE = 0.1
#: Возгласы, которые словарь читает не так: «ba» для него — буквы «би-эй».
RESPELLED: Mapping[str, str] = {
    "ba": "bah", "aah": "ah", "aaa": "ah", "lah": "la", "dah": "da", "pah": "pa", "ooo": "ooh", "woah": "whoa",
    "wooh": "whoo"}


def words_of(verse: Sequence[Tuple[Any, str, bool]]) -> List[Tuple[str, Tuple[Any, ...]]]:
    """Куплет ``(место, слог, кончилось ли слово)`` → слова: как их пишет словарь и места слогов."""
    out: List[Tuple[str, Tuple[Any, ...]]] = []
    letters, places = "", []
    for place, text, last in verse:
        letters, places = letters + text, [*places, place]
        if last:
            out.append((spelling(letters), tuple(places)))
            letters, places = "", []
    return out


def spelling(text: str) -> str:
    """Слово, как его пишет словарь: без знаков и номера куплета, «heav'n» — «heaven», «Noël» — «noel»."""
    plain = unicodedata.normalize("NFD", text.lower()).replace("\u2019", "'").replace("`", "'")
    word = re.sub(r"[^a-z']", "", plain).strip("'")
    word = re.sub(r"(?<=[b-df-hj-np-tv-xz])'(?=[nr]|l(?!l))", "e", word)
    word = re.sub(r"(.)\1{2,}", r"\1\1", word) if len(set(word)) > 1 else word[:3]
    return RESPELLED.get(word, word)


def language(words: Sequence[str]) -> str:
    """Язык слов: :data:`ENGLISH`; другой или слов нет — пустая строка."""
    known = [word for word in words if word]
    english = sum(word in ENGLISH_WORDS for word in known)
    return ENGLISH if english and english >= ENGLISH_SHARE * len(known) else ""


def verses_language(verses: Iterable[Sequence[Tuple[Any, str, bool]]]) -> str:
    """Язык куплетов: хватит одного на :data:`ENGLISH`; нет такого — пустая строка."""
    return next(filter(None, (language([word for word, _places in words_of(verse)]) for verse in verses)), "")


def sung_language(material: ScoreMaterial) -> str:
    """Язык слов, которые хор споёт, — у любой из партий; таких нет — пустая строка."""
    return verses_language(verse for part in material.sung for verse in part.verses)


__all__ = ["ENGLISH", "ENGLISH_SHARE", "ENGLISH_WORDS", "RESPELLED", "language", "spelling", "sung_language",
           "verses_language", "words_of"]
