"""Сколько у робота взяли на остановке маршрута с целью: «продай три газеты» - «давайте две» (rob_box_project#6270).

Счёт вела одна модель (``knowledge.GOAL_DONE_FIELD``) и теряла его: на один и тот же запрос хода (сухой стенд 27.12.2026,
по 16 ответов) «Давайте одну, беру» она отметила 6 раз, «Возьму одну» - 5, а на «Спасибо, до свидания» того, кто уже купил,
8 раз поставила ещё одну. Ясные слова читает код (:func:`taken`), неясные - отметка модели, пока на остановке ничего не
засчитано (:func:`told`). Словарь закрытый: чего в нём нет, то не покупка. Саму цель, если модель её не поставила, код
тоже читает из просьбы (:func:`named`).
"""

from __future__ import annotations

from typing import FrozenSet, Mapping, Optional, Sequence, Tuple

from rob_box_dialog import knowledge as kn
from rob_box_dialog.command import Goal
from rob_box_dialog.spoken_numbers import amounts
from rob_box_dialog.waypoint_names import same_word, tokens

#: Глагол просьбы - вид цели (``knowledge.GOAL_KINDS``), по началу слова: «распродай», «раздавай», «опроси».
GOALS: Mapping[str, Tuple[str, ...]] = {
    "sell": ("прода", "распрода"), "give": ("разда",), "ask": ("опрос", "опраш")}
#: Кому: «раздай людям три листовки».
PEOPLE: FrozenSet[str] = frozenset(("людям", "всем", "гостям", "ребятам", "коллегам", "им", "минимум", "ровно", "штук"))
#: Берут: одного слова хватает - «беру», «хорошо, возьму».
TAKE: FrozenSet[str] = frozenset((
    "беру", "берем", "возьму", "возьмем", "куплю", "купим", "покупаю", "покупаем", "забираю", "забираем", "заберу",
    "заберем"))
#: Просят: само по себе - ещё не покупка («давайте потом поговорим»), с числом или вещью - да.
ASK_FOR: FrozenSet[str] = frozenset((
    "давайте", "давай", "дайте", "дай", "заверните", "хочу", "хотим", "хотел", "хотела", "хотели", "можно", "мне", "нам"))
#: Не берут или не сейчас: решает модель.
NOT_NOW: FrozenSet[str] = frozenset((
    "не", "нет", "ни", "потом", "позже", "если", "уже", "подумаю", "подумаем", "завтра"))
#: Чем обрастает просьба: между глаголом и числом, вокруг «давайте».
AROUND: FrozenSet[str] = frozenset((
    "а", "и", "ну", "да", "о", "вот", "еще", "я", "мы", "бы", "тогда", "тоже", "пожалуйста", "спасибо", "хорошо", "ладно",
    "отлично",
    "конечно", "пожалуй", "хотя", "сразу", "просто", "только", "лучше", "себе", "уговорил", "уговорили", "убедил", "убедили",
    "сюда", "свежую", "свежие"))
#: Чем вещь зовут, не называя её.
PIECES: FrozenSet[str] = frozenset((
    "штука", "штуку", "штуки", "штук", "штучку", "штучки", "экземпляр", "экземпляра", "экземпляров", "номер", "номера",
    "номеров"))
#: После «одну» - уже не вещь: «одну для коллеги», «две на двоих».
BEYOND: FrozenSet[str] = frozenset(("для", "на", "в", "с", "за", "от", "под", "по", "к", "но", "что"))
#: Число о другом: «через пять минут», «за сто рублей».
MEASURES: Tuple[str, ...] = (
    "минут", "секунд", "час", "раз", "рубл", "копе", "процент", "метр", "этаж", "лет", "год", "дня", "дней", "человек")
#: Прощаются и благодарят: :data:`PARTING` есть в реплике, прочее в ней - из :data:`PARTING_AROUND`.
PARTING: FrozenSet[str] = frozenset((
    "спасибо", "благодарю", "благодарим", "свидания", "свиданья", "пока", "доброго", "счастливо", "прощай", "прощайте",
    "удачи",
    "бывай", "бывайте", "увидимся", "удачной"))
PARTING_AROUND: FrozenSet[str] = frozenset((
    "до", "всего", "хорошего", "хорошей", "дня", "вечера", "дороги", "торговли", "работы", "продажи", "встречи", "скорой",
    "большое", "огромное", "вам", "тебе", "вас", "тебя", "и", "ну", "а", "все", "ладно", "хорошо"))


def named(text: str) -> Optional[Goal]:
    """Цель маршрута словами просьбы: «раздай три листовки» - раздать 3, «опроси троих» - опросить 3; числа сразу после
    глагола нет - ``None``. Модель её обычно кладёт в команду сама, а забыла (сухой стенд 27.12.2026: 2 раза из 50) -
    счёта не было бы вовсе."""
    words = tokens(text)
    for start, word in enumerate(words):
        kind = next((kind for kind, stems in GOALS.items() if word.startswith(stems)), None)
        told_next = next(((at, size, amount) for at, size, amount in amounts(words) if at > start), None)
        if kind is None or told_next is None:
            continue
        at, size, amount = told_next
        thing = words[at + size] if at + size < len(words) else ""
        if all(word in AROUND or word in PEOPLE for word in words[start + 1:at]) and 1 <= amount <= kn.GOAL_TARGET_MAX:
            return Goal(kind, amount, "" if kind == "ask" or thing in BEYOND | AROUND else thing)
    return None


def told(goal: Goal, text: str, marked: Optional[int], here: int) -> int:
    """Сколько прибавить к счёту цели за слова человека ``text`` на остановке. ``marked`` - отметка модели (``None`` - не
    поставила), ``here`` - сколько на этой остановке уже засчитано. После первой продажи вторую считает только код: отметка
    модели там - почти всегда та же покупка ещё раз («Спасибо, до свидания», «аудиторию сто один пропусти, там закрыто» -
    сухой стенд 27.12.2026). Опрос («опроси троих») - кто ответил, того и опросили: без отметки первый ответ на остановке -
    один человек, прощание - не ответ."""
    if goal.kind == "ask":
        return int(not here) if marked is None else 0 if here and parting(text) else marked
    read = taken(text, goal.item)
    if read is not None:
        return read
    return 0 if here else marked or 0


def taken(text: str, item: str = "") -> Optional[int]:
    """Сколько взяли: «давайте две» - 2, «беру» - 1, «ещё одну, пожалуйста» с «дайте» - 1. ``None`` - по словам не решить:
    отказ, «потом», вопрос о цене, несколько чисел («одну мне и две ему»). ``item`` - что продают (``Goal.item``)."""
    words, thing = tokens(text), tokens(item)
    if NOT_NOW & set(words):
        return None
    said = [(at, size, amount) for at, size, amount in amounts(words) if not _measured(words, at + size)]
    if len(said) > 1:
        return None
    if said:
        at, size, amount = said[0]
        named = _named(words[:at] + words[at + size:], thing)
        return amount if named or _asked_for(words, at, at + size, thing) and _ends_well(words, at + size, thing) else None
    if TAKE & set(words):
        return 1
    return 1 if ASK_FOR & set(words) and all(_known(word, thing) for word in words) else None


def parting(text: str) -> bool:
    """Вся реплика - благодарность или прощание: «Спасибо, до свидания», «Ну всё, пока»."""
    words = set(tokens(text))
    return bool(words & PARTING) and words <= PARTING | PARTING_AROUND


def _known(word: str, thing: Sequence[str]) -> bool:
    return word in TAKE | ASK_FOR | AROUND | PIECES or _is(word, thing)


def _named(rest: Sequence[str], thing: Sequence[str]) -> bool:
    """Глагола нет, а просьба есть: «две газеты», «одну, пожалуйста», «и ещё две»; ``rest`` - слова без числа. Голое «пять»
    - ответ и на другой вопрос."""
    asks = any(word in ("пожалуйста", "еще") or word in PIECES or _is(word, thing) for word in rest)
    return asks and all(_known(word, thing) for word in rest)


def _asked_for(words: Sequence[str], start: int, end: int, thing: Sequence[str]) -> bool:
    """Просят ли именно столько: глагол стоит перед числом («давайте мне ещё две») или сразу после («две беру»); между
    ними - слова из :data:`AROUND` и сама вещь."""
    def near(side: Sequence[str]) -> bool:
        between = next((at for at, word in enumerate(side) if word in TAKE | ASK_FOR), None)
        return between is not None and all(_known(word, thing) for word in side[:between])

    return near(words[:start][::-1]) or near(words[end:])


def _ends_well(words: Sequence[str], at: int, thing: Sequence[str]) -> bool:
    """Число - о вещи: дальше она сама, «штуки», конец фразы или уже не про неё («для коллеги»). «Один анекдот» - нет."""
    if at >= len(words):
        return True
    word = words[at]
    return word in AROUND | PIECES | BEYOND | TAKE | ASK_FOR or _is(word, thing)


def _measured(words: Sequence[str], at: int) -> bool:
    return at < len(words) and words[at].startswith(MEASURES)


def _is(word: str, thing: Sequence[str]) -> bool:
    return any(same_word(word, part) for part in thing)


__all__ = ["named", "parting", "taken", "told"]
