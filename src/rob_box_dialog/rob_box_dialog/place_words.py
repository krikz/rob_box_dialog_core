"""Какие места назвал человек: «сто первую пропусти, там закрыто» - это «аудитория 101» (ADR-0165 §9.2) - и куда
обещает ехать робот.

Распознавание пишет номера словами («в аудитории сто один»), а на карте они цифрами. ``waypoint_names`` (копия модуля
тула) разбирает одно имя - то, что прислала модель; здесь - вся реплика человека: имён в ней бывает несколько, а
вокруг них другие слова.
"""

from __future__ import annotations

import re
from typing import Dict, FrozenSet, Iterable, Tuple

from rob_box_dialog.spoken_numbers import with_digits
from rob_box_dialog.waypoint_names import same_word, tokens
from rob_box_dialog.words import going_claims

#: С этими словами просьба зовёт и туда, где места не назвала: «…и вернись», «…и доложи начальнику».
BEYOND: FrozenSet[str] = frozenset((
    "вернись", "вернитесь", "возвращайся", "возвращайтесь", "обратно", "назад", "домой", "доложи", "доложите",
    "отчитайся", "передай", "передайте", "сообщи", "сообщите"))
_SENTENCES = re.compile(r"[^.!?…]+")
#: После этих слов - уже не сейчас: «еду в столовую, потом в холл», «дальше еду в холл».
_LATER = re.compile(r"\b(?:дальше|потом|затем|после|следом|позже)\b", re.IGNORECASE)


def named_places(text: str, places: Iterable[str]) -> Tuple[str, ...]:
    """Места из ``places``, которые названы в словах человека, в порядке перечня: все слова имени в любом падеже («в
    столовую»), а у места с номером хватает и номера («сто первую»), если он в перечне один. Место, чьё имя целиком
    вошло в другое названное («холл» и «холл 2»), не в счёт."""
    said = with_digits(tokens(text))
    names = {place: with_digits(tokens(place)) for place in dict.fromkeys(places)}
    named = [place for place, words in names.items() if words and _named(words, said, names)]
    return tuple(place for place in named
                 if not any(set(names[place]) < set(names[other]) for other in named))


def listed_places(text: str, places: Iterable[str]) -> Tuple[str, ...]:
    """Места, которые просьба перечислила сама («объедь столовую и аудиторию сто один»): ехать - только в них. Место одно
    («встреть гостей в холле и проведи по этажу») или зовут и туда, где места не назвали (:data:`BEYOND`), - ``()``."""
    named = named_places(text, places)
    return named if len(named) > 1 and not BEYOND & set(tokens(text)) else ()


def says_it_goes(text: str, places: Iterable[str]) -> Tuple[str, ...]:
    """Места из ``places``, куда реплика робота обещает ехать сейчас (``words.going_claims``): «Хорошо, еду сразу в
    холл.», «Тогда поеду на кухню, потом остальное.» - кухня. Место, до которого очередь дойдёт позже (:data:`_LATER`),
    не в счёт; места нет или ехать не обещают - ``()``."""
    known = tuple(places)
    now = (_LATER.split(sentence)[0] for sentence in _SENTENCES.findall(text or ""))
    return next((named for part in now if going_claims(part) and (named := named_places(part, known))), ())


def _named(words: Tuple[str, ...], said: Tuple[str, ...], names: Dict[str, Tuple[str, ...]]) -> bool:
    """Названо ли имя ``words`` в сказанном: целиком или одним номером, который есть только у него."""
    if all(any(same_word(heard, word) for heard in said) for word in words):
        return True
    numbers = {word for word in words if word.isdigit()}
    return bool(numbers) and numbers <= set(said) and sum(numbers <= set(other) for other in names.values()) == 1


__all__ = ["listed_places", "named_places", "says_it_goes"]
