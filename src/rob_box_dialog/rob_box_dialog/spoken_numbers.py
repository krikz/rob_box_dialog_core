"""Числа, которые человек сказал словами: номер комнаты («сто первая» - 101) и сколько чего («три газеты», «троих»).

Распознавание пишет числа словами: «в аудитории сто один». Номером число становится вместе с порядковым и сотнями, а
счётом - само по себе: «второй этаж» и «сто один» - не «сколько».
"""

from __future__ import annotations

from typing import Dict, FrozenSet, Iterator, List, Optional, Sequence, Tuple

from rob_box_dialog.plan.repeats import NUMERAL_GENITIVE, NUMERAL_ORDINAL, NUMERAL_WORDS
from rob_box_dialog.waypoint_names import tokens

#: Числа словом; сотни - начало номеров комнат: «двести восьмая».
CARDINALS: Dict[str, int] = {
    **NUMERAL_GENITIVE, **NUMERAL_WORDS, "одну": 1,
    "двести": 200, "триста": 300, "четыреста": 400, "пятьсот": 500, "шестьсот": 600, "семьсот": 700, "восемьсот": 800,
    "девятьсот": 900,
}
#: Порядковые - по основе и окончанию: «перв|ую», «восьм|ой», «трет|ью».
ORDINAL_STEMS: Dict[str, int] = {word[:-2]: value for word, value in NUMERAL_ORDINAL.items()}
ORDINAL_ENDINGS: FrozenSet[str] = frozenset((
    "ый", "ий", "ой", "ая", "ое", "ую", "ым", "ом", "ые", "ых", "ого", "ому", "ыми",
    "ья", "ье", "ью", "ьей", "ьем", "ьим", "ьего", "ьему"))
#: Сколько людей - собирательным («опроси троих») и сколько штук - словом («пару газет»).
COLLECTIVE_STEMS: Dict[str, int] = {
    "дво": 2, "тро": 3, "четвер": 4, "пятер": 5, "шестер": 6, "семер": 7, "восьмер": 8, "девятер": 9, "десятер": 10}
COLLECTIVE_ENDINGS: FrozenSet[str] = frozenset(("е", "их", "им", "ими", "о", "ых", "ым", "ыми"))
AMOUNTS: Dict[str, int] = {
    "пара": 2, "пару": 2, "пары": 2, "парочка": 2, "парочку": 2, "десяток": 10, "десятка": 10, "дюжина": 12, "дюжину": 12, "дюжины": 12,
    "полдюжины": 6}


def _value(word: str) -> Tuple[Optional[int], bool]:
    """Число словом и кончается ли на нём номер: порядковое («первую») всегда последнее. Не число - ``(None, True)``."""
    if word in CARDINALS:
        return CARDINALS[word], False
    for cut in range(2, 5):
        if word[-cut:] in ORDINAL_ENDINGS and word[:-cut] in ORDINAL_STEMS:
            return ORDINAL_STEMS[word[:-cut]], True
    return None, True


def _number_at(words: Sequence[str], start: int) -> Tuple[int, int, bool]:
    """Число со слова ``start``, сколько слов оно заняло и порядковое ли: «сто первую» - 101, два, да. После сотен идёт
    меньше сотни, после десятков - единица: «сто один двести два» - два числа. Не число - ``(0, 0, False)``."""
    total, used, room, last = 0, 0, 1000, False
    for word in words[start:]:
        value, ordinal = _value(word)
        if value is None or value >= room or (used and not value):
            break
        total, used, last = total + value, used + 1, ordinal
        room = 100 if value >= 100 else 10 if value >= 20 else 0
        if last:
            break
    return total, used, last


def _spans(words: Sequence[str]) -> Iterator[Tuple[str, Optional[int], bool]]:
    """Слова и числа по порядку: ``(слово, None, False)`` или ``(цифры, число, порядковое ли)``."""
    at = 0
    while at < len(words):
        number, used, ordinal = _number_at(words, at)
        yield (str(number), number, ordinal) if used else (words[at], None, False)
        at += used or 1


def with_digits(words: Sequence[str]) -> Tuple[str, ...]:
    """Те же слова, а числа - цифрами: «аудиторию сто первую» - «аудиторию», «101»."""
    return tuple(word for word, _, _ in _spans(words))


def amounts(words: Sequence[str]) -> List[Tuple[int, int, int]]:
    """Сколько чего названо в словах, по порядку: ``(с какого слова, сколько слов, число)``. Порядковые («на втором
    этаже») - не счёт."""
    found, at = [], 0
    while at < len(words):
        number, used, ordinal = _number_at(words, at)
        if not used:
            number, used, ordinal = _amount(words[at]), 1, False
        if number and not ordinal:
            found.append((at, used, number))
        at += used
    return found


def _amount(word: str) -> int:
    """Число одним словом не из числительных: «10», «пару», «троих»; не оно - 0."""
    if word.isdigit():
        return int(word)
    return AMOUNTS.get(word) or next((value for stem, value in COLLECTIVE_STEMS.items()
                                      if word.startswith(stem) and word[len(stem):] in COLLECTIVE_ENDINGS), 0)


def counts(text: str) -> FrozenSet[int]:
    """Сколько чего человек назвал: «продай три газеты» - 3, «опроси троих» - 3, «пару листовок» - 2, «10 штук» - 10."""
    return frozenset(number for _, _, number in amounts(tokens(text)))


__all__ = ["amounts", "counts", "with_digits"]
