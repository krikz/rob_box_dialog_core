"""Слова под нотами партитуры (rob_box_project#5542): из слогов — слова, как их пишет словарь, и язык.

Хор поёт слова, которые умеет прочесть движок голоса: английские — по словарю, русские — по буквам. Поэтому язык нужен
дважды: индексу партитур (``works.score_index_row``) — искать песню со словами, и раскладке (``arrange.score_words``) —
петь ли их.
"""

from __future__ import annotations

import re
import unicodedata
from typing import Any, Iterable, List, Mapping, Sequence, Tuple

from .material import ScoreMaterial

ENGLISH, RUSSIAN = "en", "ru"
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
_CYRILLIC, _RUSSIAN = re.compile("[\u0400-\u04ff]"), frozenset("абвгдеёжзийклмнопрстуфхцчшщъыьэюя")
#: Латинские буквы, которыми набирают русское слово по ошибке: «Bеликий».
_TWINS = str.maketrans("abcehkmoptxy", "авсенкмортху")
#: Слова песен, где вместо «ё» пишут «е», а движок читает как написано. «Все» и «всё» по одному слову не различить.
_YO_WORDS = frozenset(
    "её ещё моё твоё своё чьё моём твоём своём нём идёт пойдёт придёт найдёт уйдёт войдёт пройдёт ждёт поёт поём споём "
    "зовёт живёт живём даёт ведёт поведём проведёшь несёт цветёт растёт пьёт бьёт льёт падёт влечёт воспоёт придём "
    "пойдём найдём сметём нашёл пришёл ушёл шёл звёзды звёзд слёзы слёз путём озёр полёт мёд лёд мёда утёс тяжёл тёмен "
    "прощён прощённый спасённым берёза берёзы пчёлки ёлка ёлочка ещё счёт орёл костёр".split())
_YO_STEMS = "чёрн тёмн зелён далёк весёл тёпл жёлт твёрд мёртв".split()
_YO: Mapping[str, str] = {word.replace("ё", "е"): word for word in (*_YO_WORDS, *_YO_STEMS)}
#: «Тёмный», но «темно» и «темница»: «ё» — только у прилагательных, и только в начале слова: «вечерний» — не «чёрный».
#: Перед ним бывает предлог, спетый слитно, и «не».
_YO_ADJECTIVE = re.compile(
    f"^(не|[вкс])?({'|'.join(stem.replace('ё', 'е') for stem in _YO_STEMS)})"
    "(?=(?:[ыи]й|[ао]я|ое|[ыи]е|ого|ому|ой|ую|ою|[ыи]м|[ыи]х|[ыи]ми)$)")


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
    if _CYRILLIC.search(text):
        return _by_letters(text)
    plain = unicodedata.normalize("NFD", text.lower()).replace("\u2019", "'").replace("`", "'")
    word = re.sub(r"[^a-z']", "", plain).strip("'")
    word = re.sub(r"(?<=[b-df-hj-np-tv-xz])'(?=[nr]|l(?!l))", "e", word)
    word = re.sub(r"(.)\1{2,}", r"\1\1", word) if len(set(word)) > 1 else word[:3]
    return RESPELLED.get(word, word)


def _by_letters(text: str) -> str:
    """Слово кириллицей, как его прочесть: предлог слитно, «ъ» старой записи на конце молчит, протянутая гласная — одна
    («винооград» — уже ноты), «ё» на месте."""
    word = re.sub(r"[\W\d_]", "", unicodedata.normalize("NFC", text.lower()).translate(_TWINS))
    word = re.sub(r"([аыуэюя])\1+|([еиоё])\2{2,}", r"\1\2", word).removesuffix("ъ")
    return _YO.get(word) or _YO_ADJECTIVE.sub(lambda found: (found[1] or "") + _YO[found[2]], word)


def language(words: Sequence[str]) -> str:
    """Язык слов: :data:`ENGLISH` или :data:`RUSSIAN`; другой или слов нет — пустая строка."""
    known = [word for word in words if word]
    latin = [word for word in known if not _CYRILLIC.search(word)]
    english = sum(word in ENGLISH_WORDS for word in latin)
    if english and english >= ENGLISH_SHARE * len(latin):
        return ENGLISH
    return RUSSIAN if known and all(map(is_russian, known)) else ""


def is_russian(word: str) -> bool:
    """Русскими ли буквами слово: «ї», «ј» — уже другой язык, «ъ» между согласными — болгарский."""
    return _RUSSIAN.issuperset(word) and not re.search("ъ(?![еёюя])", word)


def verses_language(verses: Iterable[Sequence[Tuple[Any, str, bool]]]) -> str:
    """Язык куплетов — первого, который хор прочтёт; нет такого — пустая строка."""
    return next(filter(None, (language([word for word, _places in words_of(verse)]) for verse in verses)), "")


def sung_language(material: ScoreMaterial) -> str:
    """Язык слов, которые хор споёт, — у любой из партий; таких нет — пустая строка."""
    return verses_language(verse for part in material.sung for verse in part.verses)


__all__ = ["ENGLISH", "ENGLISH_SHARE", "ENGLISH_WORDS", "RESPELLED", "RUSSIAN", "is_russian", "language", "spelling",
           "sung_language", "verses_language", "words_of"]
