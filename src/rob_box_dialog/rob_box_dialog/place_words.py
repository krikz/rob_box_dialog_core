"""Какие места назвал человек: «сто первую пропусти, там закрыто» - это «аудитория 101» (ADR-0165 §9.2).

Распознавание пишет номера словами («в аудитории сто один»), а на карте они цифрами. ``waypoint_names`` (копия модуля
тула) разбирает одно имя - то, что прислала модель; здесь - вся реплика человека: имён в ней бывает несколько, а
вокруг них другие слова.
"""

from __future__ import annotations

from typing import Dict, FrozenSet, Iterable, Optional, Sequence, Tuple

from rob_box_dialog.plan.repeats import NUMERAL_GENITIVE, NUMERAL_ORDINAL, NUMERAL_WORDS
from rob_box_dialog.waypoint_names import same_word, tokens

#: Числа словом; сотни - начало номеров комнат: «двести восьмая».
CARDINALS: Dict[str, int] = {
    **NUMERAL_GENITIVE, **NUMERAL_WORDS,
    "двести": 200, "триста": 300, "четыреста": 400, "пятьсот": 500, "шестьсот": 600, "семьсот": 700, "восемьсот": 800,
    "девятьсот": 900,
}
#: Порядковые - по основе и окончанию: «перв|ую», «восьм|ой», «трет|ью».
ORDINAL_STEMS: Dict[str, int] = {word[:-2]: value for word, value in NUMERAL_ORDINAL.items()}
ORDINAL_ENDINGS: FrozenSet[str] = frozenset((
    "ый", "ий", "ой", "ая", "ое", "ую", "ым", "ом", "ые", "ых", "ого", "ому", "ыми",
    "ья", "ье", "ью", "ьей", "ьем", "ьим", "ьего", "ьему"))


def _value(word: str) -> Tuple[Optional[int], bool]:
    """Число словом и кончается ли на нём номер: порядковое («первую») всегда последнее. Не число - ``(None, True)``."""
    if word in CARDINALS:
        return CARDINALS[word], False
    for cut in range(2, 5):
        if word[-cut:] in ORDINAL_ENDINGS and word[:-cut] in ORDINAL_STEMS:
            return ORDINAL_STEMS[word[:-cut]], True
    return None, True


def _number_at(words: Sequence[str], start: int) -> Tuple[int, int]:
    """Номер со слова ``start`` и сколько слов он занял: «сто первую» - 101 и два. После сотен идёт меньше сотни, после
    десятков - единица: «сто один двести два» - два номера. Не число - ``(0, 0)``."""
    total, used, room = 0, 0, 1000
    for word in words[start:]:
        value, last = _value(word)
        if value is None or value >= room or (used and not value):
            break
        total, used = total + value, used + 1
        room = 100 if value >= 100 else 10 if value >= 20 else 0
        if last:
            break
    return total, used


def with_digits(words: Sequence[str]) -> Tuple[str, ...]:
    """Те же слова, а числа - цифрами: «аудиторию сто первую» - «аудиторию», «101»."""
    out, at = [], 0
    while at < len(words):
        number, used = _number_at(words, at)
        out.append(str(number) if used else words[at])
        at += used or 1
    return tuple(out)


def named_places(text: str, places: Iterable[str]) -> Tuple[str, ...]:
    """Места из ``places``, которые названы в словах человека, в порядке перечня: все слова имени в любом падеже («в
    столовую»), а у места с номером хватает и номера («сто первую»), если он в перечне один. Место, чьё имя целиком
    вошло в другое названное («холл» и «холл 2»), не в счёт."""
    said = with_digits(tokens(text))
    names = {place: with_digits(tokens(place)) for place in dict.fromkeys(places)}
    named = [place for place, words in names.items() if words and _named(words, said, names)]
    return tuple(place for place in named
                 if not any(set(names[place]) < set(names[other]) for other in named))


def _named(words: Tuple[str, ...], said: Tuple[str, ...], names: Dict[str, Tuple[str, ...]]) -> bool:
    """Названо ли имя ``words`` в сказанном: целиком или одним номером, который есть только у него."""
    if all(any(same_word(heard, word) for heard in said) for word in words):
        return True
    numbers = {word for word in words if word.isdigit()}
    return bool(numbers) and numbers <= set(said) and sum(numbers <= set(other) for other in names.values()) == 1


__all__ = ["named_places", "with_digits"]
