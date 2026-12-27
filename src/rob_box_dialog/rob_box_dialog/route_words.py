"""Слова о маршруте, что уже идёт (ADR-0165 §6): просит ли человек дальше не ехать и пообещал ли робот остаться.

Живая модель на сухом стенде 27.12.2026: на остановке ей сказали «не надо туда ехать, там никого нет». Раз она ответила
«Понял, не поеду», раз промолчала - и оба раза робот поехал: стопа маршрута она не позвала. Запрет, названный глаголом
езды, код понимает сам, а обещание остаться держит за модель (``turn.halt_by_words``, ``turn.keep_promise``).
"""

from __future__ import annotations

from typing import FrozenSet, Set

from rob_box_dialog.tools_view import motion_named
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
#: С этими словами речь о том, как ехать, о прошлом или о самом человеке: «не едь так быстро», «не надо было ехать».
NOT_A_BAN: FrozenSet[str] = frozenset((
    "так", "быстро", "быстрее", "медленно", "медленнее", "громко", "было", "мне", "почему", "зачем"))
#: Рядом с запретом зовут в другое место: «не надо туда ехать, лучше в холл».
ELSEWHERE: FrozenSet[str] = frozenset(("лучше", "вместо", "сразу", "сначала"))
#: Робот говорит, что остаётся; «пока» и «если» - ещё не решение.
STAYING: FrozenSet[str] = frozenset(("остаюсь", "останусь", "остаемся", "останемся"))
GOING: FrozenSet[str] = frozenset(("еду", "едем", "поеду", "поедем", "уеду", "уедем"))
UNDECIDED: FrozenSet[str] = frozenset(("пока", "если", "когда", "прежде"))


def told_not_to_go(text: str) -> bool:
    """Просит ли человек не ехать глаголом езды: «не надо туда ехать, там никого нет», «дальше не езди». Рядом зовут в
    другое место («туда не езди, поезжай в холл», «…лучше в холл») - нет: куда ехать, решает модель. «Не надо» и
    «дальше не надо» без глагола - тоже нет: так отказываются и от газеты."""
    words = name_tokens(text or "")
    if set(words) & (NOT_A_BAN | ELSEWHERE):
        return False
    ban: Set[int] = set()
    for at in (index for index, word in enumerate(words) if word == "не"):
        after = "".join(words[at + 1:at + 2])
        if after in FORBIDDEN:
            ban |= {at, at + 1}
        elif after in NEEDLESS:
            ban |= {at, at + 1, *_riding_near(words, at)} if _riding_near(words, at) else set()
    rest = " ".join(word for index, word in enumerate(words) if index not in ban)
    return bool(ban) and not motion_named(rest)


def _riding_near(words, at: int) -> Set[int]:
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


__all__ = ["says_it_stays", "told_not_to_go"]
