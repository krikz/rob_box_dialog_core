"""Чего ждёт дело на потом по знаку рукой (``later``, ADR-0182): «когда подниму руку, подъезжай», «подъезжай к тому, кто поднимет руку»,
«когда помашу, сфотографируй нас».

Знак один: рука выше головы, ключ - «*hand_up». Машут обычно у лица и коротко, по пяти кадрам в секунду этого не разобрать, - поэтому
«когда помашу» и «когда подам знак» - тоже о руке выше головы, и робот, обещая, так и говорит (:func:`condition`). Чья рука, он не знает:
«когда Маша поднимет руку» - кто угодно. Различает ли он руки сейчас, знает хозяин списка (``later.Later``, ``sees``); нет - честный отказ.
"""

from __future__ import annotations

import re
from typing import Any, Iterable, Mapping, Sequence

HAND_UP = "hand_up"
#: Что узнаёт робот по рукам.
SIGNS = (HAND_UP,)
_HANDS, _HAND = ("ручк", "ручонк", "ладон", "ладош"), frozenset("рука руку руки руке рукой рукою рук руками".split())  # не «руководитель»
#: Поднимают - руку: «подниму трубку», «поднимется ветер» - не знак. Машут и без неё, но «машина» не машет, а «машу» - чаще Машу.
_RAISES, _OVER = ("подним", "подня", "подыма", "вскин"), ("вверх", "наверх", "кверху", "над", "выше")
_WAVES = ("помаш", "помах", "махну", "махне", "маха")
_WAVING, _MASHA = frozenset("машешь машет машем машете машут".split()), "машу"
_GIVES, _SIGNAL = ("дам", "дашь", "даст", "дадим", "дадите", "дадут", "подам", "подаш", "подаст", "подад", "покаж", "сдела"), ("знак",)
#: «Махну на всё рукой», «поднимет руку на ребёнка» - не знак.
_AT = "на"
#: Чья рука: просившего - «когда поднимешь», его и друзей - «когда поднимете», любого другого - «когда кто-нибудь поднимет».
_MINE = frozenset("я ты подниму поднимешь поднял подняла подымаю вскину вскинешь помашу помашешь помахаю помахаешь махну махнешь машу машешь дам дашь "
                  "подам подашь покажу покажешь сделаю сделаешь".split())
_OURS = frozenset("мы вы поднимем поднимете подымем вскинем вскинете помашем помашете помахаем помахаете махнем махнете машем машете дадим дадите подадим "
                  "подадите покажем покажете сделаем сделаете".split())
_SAID: Mapping[bool, str] = {True: "когда поднимете руки выше головы", False: "когда поднимешь руку выше головы"}
_ANYBODY = "когда кто-нибудь поднимет руку выше головы"
#: «Подъезжай к тому, кто поднимет руку»: условие без «когда»; без него - «подъезжай к нему».
_THAT: Mapping[str, str] = {"к тому": "к нему", "за тем": "за ним", "с тем": "с ним", "тому": "ему", "того": "его"}
_THAT_ONE = re.compile(r"(?<!\w)(?:" + "|".join(_THAT) + r")\s*$", re.IGNORECASE)


def is_sign(key: str) -> bool:
    """Ключ знака: «*hand_up»."""
    return key[:1] == "*" and key[1:] in SIGNS


def awaited(deeds: Iterable[Any]) -> bool:
    """Ждёт ли хоть одно дело знака: только ради него хозяин списка и смотрит на людей."""
    return any(is_sign(deed.meet) and not deed.done for deed in deeds)


def key(words: Sequence[str]) -> str:
    """Знак, о котором слова условия, строчными и без «ё»; не о знаке - пусто."""
    hand = next((at for at, word in enumerate(words) if _is_hand(word)), -1)
    if hand >= 0 and words[hand + 1 : hand + 2] == [_AT]:
        return ""
    raised = hand >= 0 and (_has(words, _RAISES) or _has(words, _OVER) or _MASHA in words)
    waved = any(
        (word in _WAVING or word.startswith(_WAVES)) and words[at + 1 : at + 2] != [_AT] for at, word in enumerate(words)
    )
    return HAND_UP if raised or waved or _has(words, _SIGNAL) and _has(words, _GIVES) else ""


def of_whom(before: str, lead: str) -> bool:
    """«…к тому, кто поднимет руку» - с «кто» тоже начинается условие."""
    return lead == "кто" and before in ("тому", "тем", "того")


def to_him(text: str) -> str:
    """Просьба, от которой отрезали «кто поднимет руку»: «подъезжай к тому» - «подъезжай к нему»."""
    return _THAT_ONE.sub(lambda found: _THAT[" ".join(found[0].lower().split())], text)


def names(word: str) -> bool:
    """Слово о знаке и само по себе: «подняли», «руку», «машут»."""
    plain = _plain(word)
    return _is_hand(plain) or plain in (*_WAVING, _MASHA) or plain.startswith((*_RAISES, *_WAVES, *_OVER))


def condition(words: Sequence[str], again: bool) -> str:
    """Условие словами робота: «когда помашу» - «когда поднимешь руку выше головы»."""
    plain = {_plain(word) for word in words}
    ours = not plain.isdisjoint(_OURS)
    said = _SAID[ours] if ours or not plain.isdisjoint(_MINE) else _ANYBODY
    return f"каждый раз, {said}" if again else said


def _is_hand(word: str) -> bool:
    return word in _HAND or word.startswith(_HANDS)


def _has(words: Sequence[str], stems: Sequence[str]) -> bool:
    return any(word.startswith(tuple(stems)) for word in words)


def _plain(word: str) -> str:
    return word.lower().replace("ё", "е")


__all__ = ["HAND_UP", "SIGNS", "awaited", "condition", "is_sign", "key", "names", "of_whom", "to_him"]
