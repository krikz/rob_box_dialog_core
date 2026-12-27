"""Просьба о деле на потом (``later``, ADR-0182): вызов тула модели → что поставить, показать, перенести или отменить.

Время из слов модели считает код (``when``): неясное не угадывается, лишние слова («через час после обеда») значат, что код его
не понял.
"""

from __future__ import annotations

import re
from datetime import datetime, timedelta
from typing import Any, Dict, FrozenSet, List, Mapping, NamedTuple, Optional, Sequence, Tuple

from rob_box_dialog.later_deed import ACT, REMIND, TIMER, Deed
from rob_box_dialog.waypoint_names import same_word, tokens
from rob_box_dialog.when import MINUTE, Moment, Phrase, moment, spans
from rob_box_dialog.words import has_word

LIST, CANCEL, MOVE = "list", "cancel", "move"
#: Чаще не повторяет, с.
EVERY_MIN_S = MINUTE
#: Слова вокруг срока, которые его не меняют: «ровно в семь», «где-то через час».
_AROUND = frozenset("ровно примерно где то около уже потом раз в и по часа время".split())
#: Какой час обычен для части дня: «завтра утром» - в девять утра, «вечером» - в семь.
_PART_HOURS: Mapping[str, int] = {"утр": 9, "дн": 2, "вечер": 7}
_SMALL = frozenset("про о об обо насчет для на под в во с к по и мне меня нам нас".split())
_ALL = frozenset("все всех".split())
#: Чем человек называет вид дела, а не само дело: «отмени таймер», «отмени напоминание про врача».
_KIND_NAMES: Mapping[str, str] = {"таймер": TIMER, "напоминание": REMIND, "напоминалка": REMIND, "будильник": REMIND}
#: Сдвинуть срок, а не назвать новый: «добавь пять минут», «отложи на полчаса», «на час раньше».
_LONGER = ("ещё", "еще", "добав", "прибав", "накин", "продл", "позже", "попозже", "отлож", "отодвин", "плюс")
_SOONER = ("раньше", "пораньше", "убав", "сократ", "минус")


class Order(NamedTuple):
    """Просьба после разбора: ``when`` - срок, ``text`` - что, ``promise`` - то же от первого лица, ``every`` - снять всё,
    ``shift`` - на сколько секунд сдвинуть прежний срок (0 - срок назван заново)."""

    do: str
    when: Optional[Moment] = None
    text: str = ""
    promise: str = ""
    every: bool = False
    shift: int = 0


def order_of(args: Mapping[str, Any], now: datetime, heard: str = "") -> Tuple[Optional[Order], str]:
    """Вызов тула - просьба или причина, почему её не понять (ключ ``later.refused.*``). ``heard`` - слова человека: что
    отменить, решают они."""
    do, said, text = str(args.get("do") or ""), str(args.get("when") or "").strip(" ."), _clean(args.get("what"))
    if do == LIST:
        return Order(LIST), ""
    if do == CANCEL:
        return _cancelled(said, text, now, heard), ""
    if do == MOVE:
        return _moved(said, text, now, heard)
    if do not in (REMIND, ACT, TIMER):
        return None, "later_unknown"
    if do != TIMER and not text:
        return None, "later_empty"
    when = _length(said, now) if do == TIMER else _moment(said, now)
    refused = _refused(when, now)
    if refused or when is None:
        return None, refused
    return Order(do, when, _untimed(text, when, now), _untimed(_clean(args.get("promise")), when, now)), ""


def _untimed(text: str, when: Moment, now: datetime) -> str:
    """Дело без его же срока. Модель повторяет срок и в обещании: «Каждые десять минут буду объезжать этаж каждые десять минут»."""
    said, rest = moment(Phrase(text), now, free=True)
    same = said and (said.every, said.after) == (when.every, when.after) and (when.every or when.after or said.at == when.at)
    return rest.spoken() if same and rest.words else text


def _refused(when: Optional[Moment], now: datetime) -> str:
    if when is None:
        return "later_no_time"
    if when.at <= now:
        return "later_past"
    return "later_often" if 0 < when.every < EVERY_MIN_S else ""


def _cancelled(said: str, text: str, now: datetime, heard: str) -> Order:
    """Что отменить. На «отмени таймер» модель шлёт и «все» - вместе с таймером снялись бы и напоминания: «всё» и вид дела - по
    словам человека."""
    every = not _ALL.isdisjoint(tokens(heard or text))
    return Order(CANCEL, _moment(said, now) if said else None, _with_kinds(text, heard), every=every)


def _with_kinds(text: str, heard: str) -> str:
    return " ".join([text, *(word for word in tokens(heard) if _kind_of(word))]).strip()


def _moved(said: str, text: str, now: datetime, heard: str) -> Tuple[Optional[Order], str]:
    """Новый срок: «давай лучше в восемь», «раз в час», «добавь ещё пять минут»."""
    shift = _shift(said, heard)
    when = None if shift else _moment(said, now)
    refused = "" if shift else _refused(when, now)
    return (None, refused) if refused else (Order(MOVE, when, _with_kinds(text, heard), shift=shift), "")


def _shift(said: str, heard: str) -> int:
    """На сколько сдвинуть; срок назван заново - 0. На «добавь ещё пять минут» модель шлёт и «ещё 5 минут», и готовые «25 минут»:
    сдвиг - то, что назвал сам человек, и без «через»: «давай попозже, через час» - это через час."""
    words = f"{said} {heard}"
    sign = -1 if has_word(words, _SOONER) else 1 if has_word(words, _LONGER) else 0
    span = next(spans(Phrase(said).line), None)
    named: Dict[int, str] = {}
    for one in spans(Phrase(heard).line):  # с предлогом срок идёт раньше, чем он же без предлога
        named.setdefault(one.seconds, one.link)
    if not sign or not span or named and named.get(span.seconds, "через") == "через":
        return 0
    return sign * span.seconds


def meant(deeds: Sequence[Tuple[Deed, datetime]], order: Order) -> List[Deed]:
    """О каких делах речь: вид, час и слова; ``datetime`` - срок дела. Модель пересказывает просьбу («объезд столовой и холла», а
    просили «объезжай столовую и холл») - то дело, где её слов больше; ни одного - такого дела нет."""
    kinds, words = _told_apart(order.text)
    hour = order.when.at if order.when and order.do == CANCEL else None
    fit = [deed for deed, at in deeds if deed.kind in kinds and (not hour or _same_hour(at, hour))]
    most = max((_said(deed, words) for deed in fit), default=0)
    return [deed for deed in fit if _said(deed, words) == most] if most or not words else []


def _told_apart(text: str) -> Tuple[FrozenSet[str], List[str]]:
    """Какого вида дело назвали (не назвали - любого) и остальные его слова: «таймер для пиццы» - таймер и «пицца»."""
    words = [word for word in tokens(text) if word not in _SMALL and word not in _ALL]
    kinds = frozenset(filter(None, map(_kind_of, words)))
    return kinds or frozenset((REMIND, ACT, TIMER)), [word for word in words if not _kind_of(word)]


def _said(deed: Deed, words: Sequence[str]) -> int:
    """Сколько из слов есть в деле."""
    told = tokens(f"{deed.text} {deed.promise}")
    return sum(any(same_word(word, other) for other in told) for word in words)


def _same_hour(one: datetime, other: datetime) -> bool:
    """«Отмени будильник на семь» - и утра, и вечера."""
    return (one.hour % 12, one.minute) == (other.hour % 12, other.minute)


def _kind_of(word: str) -> str:
    """Вид дела, который назвали этим словом: «таймеры» - таймер; другое слово - пусто."""
    return next((kind for name, kind in _KIND_NAMES.items() if same_word(word, name)), "")


def _clean(value: Any) -> str:
    return " ".join(str(value or "").split()).strip(" .«»\"")


def _length(said: str, now: datetime) -> Optional[Moment]:
    """На сколько таймер: «5 минут», «полтора часа», «5» - минуты."""
    span = next(spans(Phrase(f"{said} минут" if said.isdigit() else said).line), None)
    return Moment(now + timedelta(seconds=span.seconds), after=span.seconds) if span else None


def _moment(said: str, now: datetime) -> Optional[Moment]:
    """Срок целиком. Час не назвали - «завтра утром» - берём обычный: на когда поставлено, робот говорит, и час можно поправить."""
    usual = next((hour for part, hour in _PART_HOURS.items() if has_word(said, (part,))), 0)
    return _named(said, now) or (_named(f"{said} в {usual}", now) if usual else None)


def _named(said: str, now: datetime) -> Optional[Moment]:
    exact = re.fullmatch(r"(\d{4}-\d\d-\d\d)[T ](\d?\d):(\d\d)(?::\d\d)?", said)
    if exact:
        return Moment(datetime.fromisoformat(exact[1]) + timedelta(hours=int(exact[2]), minutes=int(exact[3])))
    for form in (said, f"в {said}", f"через {said}"):  # «7» и «20 минут» - тоже ответ на «когда»
        when, rest = moment(Phrase(form), now)
        if when and all(word.said in _AROUND for word in rest.words):
            return when
    return None


__all__ = ["CANCEL", "EVERY_MIN_S", "LIST", "MOVE", "Order", "meant", "order_of"]
