"""Слова о маршруте, что уже идёт (ADR-0165 §6, §9.2): просит ли человек дальше не ехать, пропустить место, подождать или
ехать дальше и что пообещал робот.

Живая модель на сухом стенде 27.12.2026: на остановке ей сказали «не надо туда ехать, там никого нет». Раз она ответила
«Понял, не поеду», раз промолчала - и оба раза робот поехал: стопа маршрута она не позвала. Запрет, названный глаголом
езды, код понимает сам, а обещание остаться держит за модель (``turn.halt_by_words``, ``turn.keep_promise``). То же с
«аудиторию сто один пропусти, там закрыто»: «сто первую пропускаю» - и поехал туда (``turn.skip_by_words``).
"""

from __future__ import annotations

import re
from typing import FrozenSet, Sequence, Set, Tuple

from rob_box_dialog.place_words import named_places
from rob_box_dialog.spoken_numbers import with_digits
from rob_box_dialog.tools_view import motion_named
from rob_box_dialog.waypoint_names import same_word, tokens
from rob_box_dialog.words import name_tokens

#: «Не» сразу перед таким словом - запрет ехать: «туда не езди».
FORBIDDEN: FrozenSet[str] = frozenset((
    "езди", "ездите", "едь", "едьте", "езжай", "езжайте", "поезжай", "поезжайте", "уезжай", "уезжайте", "заезжай",
    "заезжайте", "катайся", "ходи", "ходите", "иди", "идите"))
#: «Не надо» и неопределённая форма езды не дальше :data:`REACH` слов: «не надо туда ехать», «ехать туда не надо».
NEEDLESS: FrozenSet[str] = frozenset(("надо", "нужно", "стоит", "следует"))
RIDING: FrozenSet[str] = frozenset((
    "ехать", "ездить", "поехать", "съездить", "заезжать", "заехать", "уезжать", "ходить", "идти", "кататься"))
REACH = 4
#: «В холл не надо, там ремонт»: с чего фраза начинается и что стоит после «не надо».
WHERE: FrozenSet[str] = frozenset(("в", "во", "на", "к", "ко"))
AFTERWARDS: FrozenSet[str] = frozenset(("", "там", "туда", "сейчас", "сегодня", "уже", "больше"))
#: С этими словами речь о том, как ехать, о прошлом или о самом человеке: «не едь так быстро», «не надо было ехать».
NOT_A_BAN: FrozenSet[str] = frozenset((
    "так", "быстро", "быстрее", "медленно", "медленнее", "громко", "было", "мне", "почему", "зачем"))
#: «Пропусти» место маршрута; «не пропусти» - наоборот.
SKIPPING: FrozenSet[str] = frozenset((
    "пропусти", "пропустите", "пропускай", "пропускайте", "пропускаем", "пропустим", "минуй", "минуйте"))
#: С этими словами «пропусти» - дать пройти: «пропусти меня в столовую».
PASSING: FrozenSet[str] = frozenset((
    "меня", "нас", "его", "ее", "их", "человека", "людей", "женщину", "мужчину", "девушку", "ребенка", "детей",
    "коляску"))
#: Просят постоять: «подожди, пропусти человека», «погоди, кошелёк найду».
WAITING: FrozenSet[str] = frozenset((
    "подожди", "подождите", "погоди", "погодите", "постой", "постойте", "обожди", "обождите", "притормози",
    "притормозите"))
#: ...и больше ничего: с другими словами рядом отвечает модель.
WAITING_ASIDE: FrozenSet[str] = frozenset((
    "минутку", "минуту", "секунду", "секундочку", "чуть", "немного", "немножко", "пожалуйста", "тут", "здесь", "пока",
    "ну", "пропусти", "пропустите", "дай", "дайте", "пройти", "проехать", "не", "едь", "едьте", "езжай", "уезжай",
    "дальше")) | PASSING
#: Зовут ехать дальше: «поехали», «ну всё, можно ехать».
GOING_ON: FrozenSet[str] = frozenset((
    "поехали", "едем", "поезжай", "поезжайте", "езжай", "езжайте", "едь", "едьте", "ехать", "продолжай", "продолжайте",
    "продолжаем"))
GOING_ON_ASIDE: FrozenSet[str] = frozenset((
    "ну", "все", "ладно", "хорошо", "давай", "давайте", "дальше", "вперед", "можно", "можешь", "можете", "спасибо", "теперь",
    "уже", "маршрут", "по", "маршруту", "путь", "свободен", "туда", "да", "и"))
#: Рядом с запретом зовут в другое место: «не надо туда ехать, лучше в холл».
ELSEWHERE: FrozenSet[str] = frozenset(("лучше", "вместо", "сразу", "сначала"))
#: Робот говорит, что остаётся; «пока» и «если» - ещё не решение.
STAYING: FrozenSet[str] = frozenset(("остаюсь", "останусь", "остаемся", "останемся"))
GOING: FrozenSet[str] = frozenset(("еду", "едем", "поеду", "поедем", "уеду", "уедем"))
UNDECIDED: FrozenSet[str] = frozenset(("пока", "если", "когда", "прежде"))
#: ...что подождёт: «Конечно, подожду.»
PATIENT: FrozenSet[str] = frozenset(("подожду", "подождем"))
#: ...что пропустит одно место: «сто первую пропускаю».
LEAVING: FrozenSet[str] = frozenset(("пропускаю", "пропущу", "пропускаем", "пропустим"))
#: Части фразы робота: место и слово о нём стоят в одной.
_PARTS = re.compile(r"[,.;:!?—–]+|\s-\s")


def told_not_to_go(text: str) -> bool:
    """Просит ли человек не ехать глаголом езды: «не надо туда ехать, там никого нет», «дальше не езди». Рядом зовут в
    другое место («туда не езди, поезжай в холл», «…лучше в холл») - нет: куда ехать, решает модель. «Не надо» и
    «дальше не надо» без глагола - тоже нет: так отказываются и от газеты."""
    words = name_tokens(text or "")
    return _only_ban(words, _ban(words))


def told_to_skip(text: str, places: Sequence[str]) -> Tuple[str, ...]:
    """Место маршрута из ``places`` (по порядку езды), которое просят пропустить: «сто первую пропусти, там закрыто», «в
    холл не заезжай», «в холл не надо» (имя робота с реплики снято); «не надо туда ехать» - ближайшее, если за ним есть
    ещё. «Пропусти меня в столовую» - дать пройти, «не пропусти холл» - наоборот. Рядом зовут куда-то ещё или мест
    названо несколько («сто первую пропусти, а в холле спроси…») - ``()``: что из сказанного к чему, решает модель."""
    words, named = name_tokens(text or ""), named_places(text, places)
    skipping = {at for at, word in enumerate(words) if word in SKIPPING and words[max(0, at - 1)] != "не"}
    banned = skipping | _ban(words) | _short_ban(words, named)
    if not named and "туда" in words and _ban(words):
        named = tuple(places[:1]) if len(places) > 1 else ()
    return named if len(named) == 1 and not set(words) & PASSING and _only_ban(words, banned) else ()


def says_it_skips(text: str, places: Sequence[str]) -> Tuple[str, ...]:
    """Место маршрута из ``places``, которое робот пообещал пропустить: «Понял, сто первую пропускаю - еду в холл.», «В
    сто первую не поеду.» Место - из той же части фразы, где обещание; не названо или названо не одно - ``()``; «пока» и
    «если» - ещё не решение."""
    for part in _PARTS.split(text or "") if not set(name_tokens(text or "")) & UNDECIDED else ():
        named = named_places(part, places)
        if len(named) == 1 and (set(name_tokens(part)) & LEAVING or says_it_stays(part)):
            return named
    return ()


def told_to_wait(text: str) -> bool:
    """Просит ли человек подождать: «подожди минутку», «погоди, кошелёк найду» (имя робота с реплики снято). «Не жди» и
    просьба подождать где-то в другом месте («подожди меня в холле» - место называет вызывающий) - другое."""
    return bool(set(name_tokens(text or "")) & WAITING)


def only_waiting(text: str) -> bool:
    """Просьба подождать - и больше ничего: ответить может код."""
    return set(name_tokens(text or "")) <= WAITING | WAITING_ASIDE


def told_to_go_on(text: str) -> bool:
    """Зовёт ли человек ехать дальше и ничего больше не просит: «поехали», «ну всё, можно ехать дальше» (имя робота с
    реплики снято). «Поехали в холл», «поехали обедать» - нет."""
    words = set(name_tokens(text or ""))
    return bool(words & GOING_ON) and words <= GOING_ON | GOING_ON_ASIDE


def says_it_waits(text: str) -> bool:
    """Обещает ли реплика робота подождать: «Конечно, подожду.»"""
    return bool(set(name_tokens(text or "")) & PATIENT)


def _ban(words: Sequence[str]) -> Set[int]:
    """Места слов запрета: «не едь», «не надо … ехать»."""
    ban: Set[int] = set()
    for at in (index for index, word in enumerate(words) if word == "не"):
        after = "".join(words[at + 1:at + 2])
        if after in FORBIDDEN:
            ban |= {at, at + 1}
        elif after in NEEDLESS and _riding_near(words, at):
            ban |= {at, at + 1, *_riding_near(words, at)}
    return ban


def _short_ban(words: Sequence[str], named: Sequence[str]) -> Set[int]:
    """Места слов «не надо» без глагола езды: «в холл не надо, там ремонт». Перед ними - только «в» и имя места, после -
    конец или «там»: «газету в холл не надо» и «в холле не надо кричать» - о другом."""
    at = words.index("не") if "не" in words else 0
    needless, afterwards = "".join(words[at + 1:at + 2]), "".join(words[at + 2:at + 3])
    where, name = with_digits(words[1:at]), with_digits(tokens(" ".join(named)))
    short = (at > 1 and words[0] in WHERE and needless in NEEDLESS and afterwards in AFTERWARDS
             and all(any(same_word(word, part) for part in name) for word in where))
    return {at, at + 1} if short else set()


def _only_ban(words: Sequence[str], ban: Set[int]) -> bool:
    """Кроме запрета (места слов ``ban``), ехать никуда не зовут, и речь не о том, как ехать, и не о прошлом."""
    rest = " ".join(word for index, word in enumerate(words) if index not in ban)
    return bool(ban) and not set(words) & (NOT_A_BAN | ELSEWHERE) and not motion_named(rest)


def _riding_near(words: Sequence[str], at: int) -> Set[int]:
    """Места глаголов езды (:data:`RIDING`) рядом с «не надо», что стоит на месте ``at``."""
    near = range(max(0, at - REACH), min(len(words), at + 2 + REACH))
    return {index for index in near if words[index] in RIDING}


def says_it_stays(text: str) -> bool:
    """Обещает ли реплика робота дальше не ехать: «Понял, не поеду.», «Хорошо, остаюсь с вами.». «Туда не поеду, поеду
    в холл» - нет."""
    words = name_tokens(text or "")
    if set(words) & UNDECIDED:
        return False
    refused = {index + 1 for index, word in enumerate(words[:-1]) if word == "не" and words[index + 1] in GOING}
    going = {index for index, word in enumerate(words) if word in GOING}
    return bool(refused or set(words) & STAYING) and going == refused


__all__ = ["only_waiting", "says_it_skips", "says_it_stays", "says_it_waits", "told_not_to_go", "told_to_go_on",
           "told_to_skip", "told_to_wait"]
