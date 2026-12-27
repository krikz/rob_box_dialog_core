"""«Какая завтра погода?», «какие новости?», «почём доллар?» — свежее код читает до модели (ADR-0148).

Колонка 27.12.2026: на «какие сегодня новости» до звука прошло 4,3 с, и полторы из них — вызов модели, который только
выбирал ``search_web``. Здесь узнаётся вопрос, и запрос к поиску готов до неё: ответ она даёт первым же вызовом.

Вопрос — вся реплика: «какая погода в Казани и расскажи анекдот» идёт модели как шла. Слова — закрытыми таблицами: своими и
тех источников, что будут отвечать (``rob_box_core``: ``weather``, ``news``, ``rates``). Чистый модуль.
"""

from __future__ import annotations

import re
from typing import FrozenSet

from rob_box_core import news, rates, weather

#: Тул, который ходит за свежим.
TOOL = "search_web"

_WORD = re.compile(r"[a-zа-я0-9]+(?:-[a-zа-я]+)*")
#: Слова вокруг вопроса, которые его не меняют.
_AROUND: FrozenSet[str] = frozenset(
    "а ну и же вот слушай кстати интересно скажи скажите подскажи подскажите расскажи расскажите напомни узнай узнайте "
    "посмотри посмотрите глянь знаешь знаете можешь можете сказать узнать посмотреть пожалуйста мне нам ли там".split())
#: О погоде спрашивают и без этого слова: «будет завтра дождь?», «сколько градусов на улице?», «брать зонт?».
_SIGNS = ("дожд", "снег", "гроз", "мороз", "ветер", "ветрен", "гололед", "градус", "температур", "холодно", "тепло", "жарко",
          "скользко", "солнечно", "зонт")
_OUTSIDE = ("улиц", "сегодня", "завтра", "послезавтра", "выходн", "брать", "взять", "нужен")
#: «Что случилось?» — это к роботу, «что случилось в мире?» — за новостями.
_NEWS = ("новост", "мир", "стран", "росси")


def fresh_asked(text: str) -> str:
    """Запрос к поиску, если реплика целиком — вопрос о погоде, новостях или курсе; иначе пусто."""
    words = [word for word in _WORD.findall((text or "").lower().replace("ё", "е")) if word not in _AROUND]
    query = " ".join(words)
    if rates.asked(query, year=0):
        return query
    if any(word.startswith(_NEWS) for word in words) and news.asked(query):
        return query
    if any(word.startswith(_SIGNS) for word in words) and any(word.startswith(_OUTSIDE) for word in words):
        query = f"погода {query}"
    place = weather.asked(query)
    return query if place is not None and (not place or f" в {place} " in f"{query} ") else ""


__all__ = ["TOOL", "fresh_asked"]
