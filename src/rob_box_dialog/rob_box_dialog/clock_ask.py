"""«Который час?» и «какое завтра число?» — отвечает код, без модели (ADR-0148).

Живой робот 26.12.2026: на «который час» модель ответила 22 раза, и каждый раз её звали дважды — заказать тул и
пересказать его ответ. Человек ждал 1,7–2,8 с и слышал заодно день недели, дату и «вечер», о которых не спрашивал.

Вопрос — вся реплика: «который час и включи клубняк» идёт модели. Часы читает тот же тул (:data:`TOOL`), а из его данных
говорится только то, о чём спросили. Слова — закрытыми таблицами, похожее не угадывается. Чистый модуль.
"""

from __future__ import annotations

import re
from datetime import datetime, timedelta
from typing import Any, Dict, FrozenSet, Mapping, NamedTuple, Optional, Tuple

from rob_box_dialog import phrases

#: Тул, который знает время и часовой пояс робота.
TOOL = "get_current_time"

_WORD = re.compile(r"[а-яa-z0-9]+")
#: Слова вокруг вопроса, которые его не меняют; «и» связывает два вопроса о часах.
_AROUND: FrozenSet[str] = frozenset(
    "а ну так и же то вот слушай кстати интересно сейчас теперь уже там у нас мне нам не будет было был пожалуйста "
    "точное точно я спрашиваю".split())
#: «Скажи», «не подскажешь»: рядом с ними хватает одного слова (:data:`_SHORT`).
_TELL: FrozenSet[str] = frozenset(
    "скажи скажите подскажи подскажите подскажешь подскажете знаешь знаете можешь можете сказать подсказать".split())
TODAY = "сегодня"
#: День, о котором спрашивают: сдвиг от сегодня и ключ фразы.
_DAYS: Mapping[str, Tuple[int, str]] = {
    "позавчера": (-2, "clock.before_yesterday"), "вчера": (-1, "clock.yesterday"), "сегодня": (0, "clock.today"),
    "завтра": (1, "clock.tomorrow"), "послезавтра": (2, "clock.after_tomorrow"),
}


def _either_way(*questions: Tuple[str, ...]) -> FrozenSet[Tuple[str, ...]]:
    """«Сколько время» и «время сколько»: вопросительное слово говорят и последним. 2.01.2027 так спросили колонку дважды,
    и модель отвечала по семь секунд."""
    return frozenset({*questions, *((*rest, first) for first, *rest in questions)})


_TIME: FrozenSet[Tuple[str, ...]] = _either_way(
    ("который", "час"), ("сколько", "времени"), ("сколько", "время"), ("сколько", "часов"), ("какое", "время"),
    ("сколько", "на", "часах"), ("что", "на", "часах"), ("какой", "час"), ("сколько", "натикало"))
_DAY: FrozenSet[Tuple[str, ...]] = _either_way(
    ("какое", "число"), ("какая", "дата"), ("какой", "день"), ("какой", "день", "недели")) | frozenset({
    ("что", "за", "день"), ("какое", "число", "день", "недели"), ("какой", "день", "недели", "число"),
    ("какое", "число", "какой", "день", "недели"), ("какой", "день", "недели", "какое", "число"),
})
#: «Скажи точное время», «подскажи число» — тот же вопрос одним словом.
_SHORT: Mapping[Tuple[str, ...], Tuple[str, ...]] = {
    ("время",): ("какое", "время"), ("число",): ("какое", "число"), ("дату",): ("какая", "дата")}
#: «Который час и какое сегодня число» — в любом порядке.
_BOTH: FrozenSet[Tuple[str, ...]] = frozenset(
    pair for time in _TIME for day in _DAY for pair in (time + day, day + time))
_ASIDE: FrozenSet[str] = _AROUND | _TELL | frozenset(_DAYS)
_WEEKDAYS = ("понедельник", "вторник", "среда", "четверг", "пятница", "суббота", "воскресенье")
#: «Вчера была среда»: род дня недели, остальные — «был».
_WAS: Mapping[str, str] = {"среда": "была", "пятница": "была", "суббота": "была", "воскресенье": "было"}
_MONTHS = ("января", "февраля", "марта", "апреля", "мая", "июня", "июля", "августа", "сентября", "октября", "ноября",
           "декабря")
_FIRST_DAYS = ("первое", "второе", "третье", "четвёртое", "пятое", "шестое", "седьмое", "восьмое", "девятое", "десятое",
               "одиннадцатое", "двенадцатое", "тринадцатое", "четырнадцатое", "пятнадцатое", "шестнадцатое",
               "семнадцатое", "восемнадцатое", "девятнадцатое", "двадцатое")


class ClockAsk(NamedTuple):
    """О чём спросили: время, день (``сегодня``, ``завтра``…) или и то и другое; пустой день — о нём не спрашивали."""

    time: bool = False
    day: str = ""


def clock_asked(text: str) -> Optional[ClockAsk]:
    """Реплика целиком — вопрос о времени или дне; иначе ``None``: «который час был на вокзале», «сколько времени ехать»,
    «какой день самый длинный» — не про часы робота."""
    said = tuple(_WORD.findall((text or "").lower().replace("ё", "е")))
    asked = tuple(word for word in said if word not in _ASIDE)
    day, *more_days = [word for word in said if word in _DAYS] or [TODAY]
    if not _TELL.isdisjoint(said):
        asked = _SHORT.get(asked, asked)
    if more_days:
        return None
    if asked in _DAY:
        return ClockAsk(day=day)
    if day != TODAY:  # часы робота знают только «сейчас»
        return None
    if asked in _TIME:
        return ClockAsk(time=True)
    return ClockAsk(time=True, day=day) if asked in _BOTH else None


def clock_answer(asked: ClockAsk, data: Mapping[str, Any], digits: bool = False) -> Optional[str]:
    """Ответ по данным тула; ``digits`` — цифрами, для чата. Чего спросили, в данных нет — ``None``."""
    said = []
    if asked.time:
        time = str(data.get("time" if digits else "formatted_time") or "")
        if not time:
            return None
        said.append(phrases.text("clock.time", time=time))
    if asked.day:
        now = _moment(data)
        if now is None:
            return None
        shift, key = _DAYS[asked.day]
        said.append(phrases.text(key, **_day_slots(now + timedelta(days=shift), key, digits)))
    return " ".join(said)


def moment_told(when: datetime, asked: str = "") -> str:
    """Раздел ``now`` снимка хода: «воскресенье, 27 декабря 2026, 09:20» — по часам продукта, в его поясе. Назвали в
    реплике ``asked`` «вчера», «завтра» («вчерашний», «позавчера»…) — и какое это число: 2.01.2027 колонку попросили
    запомнить, что было «вчера и позавчера», и модель записала первое и второе января."""
    said = {word.partition("шн")[0] for word in _WORD.findall((asked or "").lower().replace("ё", "е"))}
    near = [f"{day} — {_date(when + timedelta(days=shift))}"
            for day, (shift, _key) in _DAYS.items() if shift and day in said]
    return "; ".join([f"{_date(when)}, {when:%H:%M}", *near])


def _date(when: datetime) -> str:
    return f"{_WEEKDAYS[when.weekday()]}, {when.day} {_MONTHS[when.month - 1]} {when.year}"


def _moment(data: Mapping[str, Any]) -> Optional[datetime]:
    try:
        return datetime.fromisoformat(str(data.get("iso") or ""))
    except ValueError:
        return None


def _day_slots(when: datetime, key: str, digits: bool) -> Dict[str, str]:
    weekday = _WEEKDAYS[when.weekday()]
    slots = {"weekday": weekday, "date": f"{when.day if digits else day_word(when.day)} {_MONTHS[when.month - 1]}"}
    return {**slots, "was": _WAS.get(weekday, "был")} if key.endswith("yesterday") else slots


def day_word(day: int) -> str:
    """Число месяца, как его называют: 26 — «двадцать шестое»."""
    if day <= 20:
        return _FIRST_DAYS[day - 1]
    if day == 30:
        return "тридцатое"
    return f"{'двадцать' if day < 30 else 'тридцать'} {_FIRST_DAYS[day % 10 - 1]}"


__all__ = ["TODAY", "TOOL", "ClockAsk", "clock_answer", "clock_asked", "day_word", "moment_told"]
