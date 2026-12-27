"""«Добавь музыку» посреди сказки или рэпа — подложку ставит код, текст остаётся как был (rob_box_project#993).

Живой робот 26.12.2026, 03:36–03:45 UTC: на «добавь музыку» посреди сказки модель 11 раз из 11 прислала сказку заново —
с другими героями или с начала, — и правка заменяла ею недочитанное. Просили только музыку.

Просьба — вся реплика, слова закрытыми таблицами: «добавь музыку повеселее», «включи калинку» решает модель. Чистый
модуль: идёт ли выступление и играет ли музыка, знает ход (``turn.back_performance``).
"""

from __future__ import annotations

from typing import FrozenSet, Mapping

from rob_box_dialog.words import name_tokens

#: «Добавь» и «подложи» — к тому, что звучит.
ADD_VERBS: FrozenSet[str] = frozenset(("добавь", "добавьте", "подбавь", "подложи", "подложите"))
#: «Включи музыку» посреди сказки — может быть, другая просьба; «включи музыку фоном» — нет.
PLAY_VERBS: FrozenSet[str] = frozenset(
    ("включи", "включите", "поставь", "поставьте", "вруби", "дай", "давай", "сделай"))
BACKGROUND: FrozenSet[str] = frozenset(("фон", "фоном", "фоне", "фоновую", "фоновой", "подложку", "подложкой"))
MUSIC: FrozenSet[str] = frozenset(
    ("музыку", "музыки", "музычку", "музычки", "музон", "бит", "бита", "битик", *BACKGROUND))
BEAT: FrozenSet[str] = frozenset(("бит", "бита", "битик"))
CALM: FrozenSet[str] = frozenset(
    ("тихую", "тихой", "спокойную", "спокойной", "легкую", "легкой", "нежную", "приятную"))
#: Слова, которые просьбу не меняют: «…немного музыки под сказку», «…какую-нибудь тихую».
AROUND: FrozenSet[str] = frozenset(
    ("а", "ну", "и", "на", "под", "к", "еще", "теперь", "сюда", "туда", "немного", "чуть", "пожалуйста", "какую-нибудь",
     "какой-нибудь", "нибудь", "какую", "это", "нее", "ней", "сказку", "сказке", "историю", "истории", "рассказ",
     "рассказу", "стих", "стихи", "стиху", "рэп", "рэпу"))
#: Подложка по виду выступления, если человек её не назвал: рэпу и песне — бит, чтению — спокойная.
BY_KIND: Mapping[str, str] = {"rap": "beat", "song": "beat"}


def backing_asked(text: str, kind: str) -> str:
    """Подложка, которую просят к выступлению вида ``kind`` (``beat``, ``calm``); ``""`` — просят не её."""
    said = frozenset(name_tokens(text or ""))
    asked = said - AROUND - CALM
    if not asked or not asked <= ADD_VERBS | PLAY_VERBS | MUSIC or not asked & MUSIC:
        return ""
    if not asked & ADD_VERBS and not (asked & PLAY_VERBS and asked & BACKGROUND):
        return ""
    if said & BEAT:
        return "beat"
    return "calm" if said & CALM else BY_KIND.get(kind, "calm")


__all__ = ["backing_asked"]
