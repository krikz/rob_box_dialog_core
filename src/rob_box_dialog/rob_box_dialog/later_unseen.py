"""Чего робот не дождётся, а просят: «когда чайник закипит, скажи», «предупреди, если пойдёт дождь» (``later``, ADR-0182).

Тула дел в срезе на такие слова не было, и модель обещала: «Слежу за ним» - а робот не следит (живая модель, 01.01.2027). С тулом она зовёт
его, и отказ честный: чего робот не заметит и чего дождётся. Обещает и с ним - повтор (``later_plans.owed``), а после него отвечает код.

Событий, которые робот замечает, здесь нет: о них - ``later_events``, ``later_meet``, ``later_hear``, ``later_sign``, ``later_spoken``.
"""

from __future__ import annotations

import re
from typing import List, NamedTuple, Optional, Sequence

from rob_box_dialog import later_events, later_meet
from rob_box_dialog.when import names_moment

_TOKEN = re.compile(r"[\w-]+|[,.;:!?—–]")
_LEADS = frozenset("когда если едва как".split())
#: «Позови, когда…» - всегда просьба сообщить.
_SHOUT = frozenset("предупреди предупредите позови позовите крикни крикните окликни окликните маякни маякните свистни свистните разбуди "
                   "разбудите оповести просигналь пискни".split())
_CALL = _SHOUT | {"сообщи", "сообщите"}
#: А «скажи, когда приедет автобус?» - вопрос о времени. Просьба она после условия, с «если» или о том, что делается само на кухне и за окном.
_SAY = frozenset("скажи скажите напиши напишите".split())
_BY_ITSELF = ("закип", "вскип", "кипит", "свар", "довар", "испеч", "пропеч", "допеч", "дожар", "поджар", "остын", "остуд", "нагре", "разогре",
              "прогре", "высох", "подсох", "постир", "достир", "стирк", "готов", "стемне", "рассвет", "растает", "наполн", "налет")
#: Что стоит между «скажи» и условием - и за «напиши»: «напиши рассказ о том, что будет, если роботы захватят мир» - не просьба сообщить.
_TO_ME = frozenset("мне нам в чат телеграм сюда сразу пожалуйста обязательно сам тогда об этом".split())
#: «Закипит», «пойдут», «сварится»: о ком-то третьем.
_THEY = re.compile(r"\w{2,}(?:[еи]т|[уюая]т)(?:ся)?")
_NOT_THEY = frozenset("нет этот тут свет привет минут брат ответ совет интернет кабинет билет пакет салат сет чат".split())
#: «Услышишь шум», «почувствуешь запах газа» - замечает сам робот; прочее о нём («если хочешь», «когда поедешь») - не событие.
_NOTICES = ("услыш", "увид", "замет", "почу", "учу")
_TO_HIM = frozenset("ты вы тебе тебя тобой вам вас твой твоя твои".split())
#: «Если ребёнок проглотит батарейку, что делать, скажи» - вопрос.
_ADVICE = ("делать", "поступ")
#: «Если Маша спросит, скажи, что я ушёл» - уговор о разговоре, а «если получится», «если найдётся минутка», «если нужно» - вежливость.
_TALK = ("спрос", "спраш", "поинтерес", "попрос", "просит", "просят", "скаж", "говор", "позвон", "звон", "ответ", "захоч", "хочет", "хотят", "может",
         "могут", "получит", "затрудн", "хват", "найдетс", "понадоб", "потребу", "нужн", "надо", "можно")


class Unseen(NamedTuple):
    """Чего просят дождаться, словами человека, и сама просьба: «когда чайник закипит» - «скажи»."""

    said: str
    rest: str


def asked(text: str) -> Optional[Unseen]:
    """Чего просят дождаться: «когда чайник закипит, скажи»; робот такое заметит, или это не просьба сообщить - ``None``."""
    words = _TOKEN.findall(text or "")
    if names_moment(text or "") or later_events.waits(text) or later_events.why_not(text) or _has(_said(words), _ADVICE):
        return None
    for start in range(len(words)):
        if _plain(words[start]) not in _LEADS:
            continue
        end = later_meet.clause_end(words, start + 1)
        if _happens(_said(words[start:end])) and _told(words, start, end):
            return Unseen(*(" ".join(word for word in part if word[:1].isalnum()) for part in (words[start:end], words[:start] + words[end:])))
    return None


def _happens(words: Sequence[str]) -> bool:
    """Случится ли что-то само: «чайник закипит», «будет дождь», «я упаду»; с «как» - только «как чайник закипит»."""
    about = words[1:]
    if not _TO_HIM.isdisjoint(about) or _has(about, _TALK) or words[-2:] == ["не", "так"]:
        return False
    his = [word for word in about if word.endswith(("шь", "шься"))]
    if his:
        return all(word.startswith(_NOTICES) for word in his)
    mine = "я" in about and any(len(word) > 3 and word.endswith(("у", "ю", "усь", "юсь")) for word in about)
    return mine or any(_THEY.fullmatch(word) and word not in _NOT_THEY for word in about)


def _told(words: Sequence[str], start: int, end: int) -> bool:
    """Просят ли сообщить - после условия или до него. «Крикни, как суп сварится» - условие, «скажи, как пройдёт встреча» - вопрос."""
    lead, after, before = _plain(words[start]), _said(words[end:]), _said(words[:start])
    if _calls(after) or _says(after):
        return True
    if lead == "как" and _said(words[start + 1:start + 2]) != ["только"]:
        return not _SHOUT.isdisjoint(before)
    itself = lead == "если" or _has(_said(words[start:end]), _BY_ITSELF)
    last = next((word for word in reversed(before) if word not in _TO_ME), "")
    return _calls(before) or itself and last in _SAY


def _says(words: Sequence[str]) -> bool:
    """«Скажи», «напиши мне» - а «напиши рассказ» нет."""
    return any(word in _SAY and (word.startswith("скаж") or _TO_ME.issuperset(words[at + 1:at + 2])) for at, word in enumerate(words))


def _calls(words: Sequence[str]) -> bool:
    """«Позови», «дай знать»."""
    return not _CALL.isdisjoint(words) or "знать" in words and not {"дай", "дайте"}.isdisjoint(words)


def _said(words: Sequence[str]) -> List[str]:
    return [_plain(word) for word in words if word[:1].isalnum()]


def _has(words: Sequence[str], stems: Sequence[str]) -> bool:
    return any(word.startswith(tuple(stems)) for word in words)


def _plain(word: str) -> str:
    return word.lower().replace("ё", "е")


__all__ = ["Unseen", "asked"]
