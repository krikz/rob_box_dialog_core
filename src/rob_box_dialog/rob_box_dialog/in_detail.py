"""«Расскажи подробно про Архыз» - рассказ, а не две фразы.

Колонка 31.12.2026, 08:40, семья только что приехала: на эту просьбу она назвала посёлок, обсерваторию и курорт - и всё. Промпт велит
отвечать в одну-две фразы, в речь помещается триста знаков, и живая модель укладывала туда же просьбу рассказать подробно - 36 ответов
из 36. Говорить долго она умеет выступлением (``perform``), но берёт его на сказку и стих.

Просьбу узнаёт код (ADR-0148) и дописывает к реплике пометку (:func:`note`). В обычном ходе её нет: «что такое Архыз?» остаётся короткой, а
промпт не растёт - он и так под потолком. Чистый модуль.
"""

from __future__ import annotations

import re
from typing import Any, FrozenSet, Optional, Sequence, Tuple

from rob_box_dialog import knowledge as kn
from rob_box_dialog.turn_log import ASSISTANT
from rob_box_dialog.words import asks_question, has_word, name_tokens, strip_wake_word

#: Сегментов в рассказе - от и до: выходит около минуты речи.
SEGMENTS: Tuple[int, int] = (4, 5)
#: Пометка кода к реплике.
NOTE = (f" [просят подробно, одной-двух фраз мало: ответь рассказом в perform - kind tale, cast [], {SEGMENTS[0]}-{SEGMENTS[1]} сегментов по"
        " 2-3 коротких предложения; факты, в которых уверен, без вопроса в конце]")

#: «Подробно» и родня. Прилагательных нет: «построй подробный маршрут» - о вещи, а не о рассказе.
_DETAIL = re.compile(r"\b(?:(?:по)?подробн(?:о|ее|ей|енько)|детальн(?:о|ее)|обстоятельно|развернуто"
                     r"|(?:в|во|со) (?:всех |всеми |мельчайших |самых )*(?:подробностях|подробностями|деталях|деталями))\b")
#: То же другими словами, только рядом с «расскажи»: «сделай побольше» - о громкости.
_MORE = re.compile(r"\b(?:побольше|больше (?:про|о|об|обо)|все (?:про|о|об|обо)|все что (?:ты )?(?:знаешь|помнишь))\b")
#: Просят короче - или не подробно.
_BRIEF = re.compile(r"\b(?:коротко|кратко|кратенько|вкратце|покороче|короче|в (?:двух|трех|паре|нескольких) (?:словах|фразах|предложениях)"
                    r"|одн(?:им|ой) (?:словом|фразой|предложением)|не (?:\w+ )?(?:по)?подробн(?:о|ее|ей)|без (?:\w+ )?подробностей)\b")
#: Просьба рассказать. Без неё «подробно» бывает и о другом деле: «нарисуй подробно», «запиши подробно».
_TELL: FrozenSet[str] = frozenset(kn.SPEECH_ASK_VERBS) | frozenset(
    "расскажешь расскажете рассказывай рассказывайте объясняй объяснишь опиши опишите описать распиши поясни поясните разъясни растолкуй "
    "доложи доложите говори".split())
#: У сказки, анекдота и песни своя длина и свои герои.
_GENRES: Tuple[str, ...] = ("сказк", "сказоч", "анекдот", "стих", "стиш", "басн", "песн", "песен", "шутк", "загад", "притч", "рэп", "куплет")
#: Просьба из одного «подробнее»: что бывает до него и что после.
_BEFORE: FrozenSet[str] = frozenset(
    "а и ну да нет давай давайте можно можешь хочу хотим хочется мне нам нужно надо еще теперь тогда вот чуть немного пожалуйста".split())
_AFTER: FrozenSet[str] = frozenset(
    "про о об обо как что почему зачем где кто когда чем чего какой какая какие пожалуйста можно давай это".split())
#: «Рассказать подробнее?» - вопрос робота, и согласие на него.
_OFFER = re.compile(r"\b(?:(?:по)?подробн(?:о|ее|ей|ости|остей)|рассказать (?:\w+ ){0,3}(?:побольше|больше|еще|дальше))\b")
_AGREES: FrozenSet[str] = frozenset(kn.YES_WORDS) | frozenset(
    "давай давайте конечно хочу хотим можно расскажи рассказывай пожалуйста очень интересно".split())


def asks(text: str, wake_words: Optional[Sequence[str]] = None) -> bool:
    """Просят рассказать подробно: «расскажи поподробнее про Байкал», «почему небо голубое, только подробно», «а подробнее?»."""
    tokens = name_tokens(strip_wake_word(text, wake_words))
    said = " ".join(tokens)
    if _BRIEF.search(said) or has_word(said, _GENRES):
        return False
    tells, found = not _TELL.isdisjoint(tokens), _DETAIL.search(said)
    if found is None:
        return tells and _MORE.search(said) is not None
    return tells or asks_question(text, wake_words) or _is_all(said[:found.start()], said[found.end():])


def _is_all(before: str, after: str) -> bool:
    """Кроме «подробнее», в реплике только связки да о чём рассказать: «а можно подробнее», «подробнее про курорт»."""
    return _BEFORE.issuperset(before.split()) and (after.split() or ["это"])[0] in _AFTER


def agreed(text: str, past: Sequence[Any], wake_words: Optional[Sequence[str]] = None) -> bool:
    """Робот спросил «Рассказать подробнее?», и человек согласен. ``past`` - окно прошлых ходов (``turn_log.WindowEntry``)."""
    tokens = name_tokens(strip_wake_word(text, wake_words))
    if not tokens or not _AGREES.issuperset(tokens) or not past or past[-1].role != ASSISTANT:
        return False
    question = re.split(r"(?<=[.!?…])\s+", past[-1].text().strip())[-1]
    return question.endswith("?") and _OFFER.search(" ".join(name_tokens(question))) is not None


def note(text: str, past: Sequence[Any], agent: str, source: str, wake_words: Optional[Sequence[str]] = None) -> str:
    """Пометка к реплике ``text`` Личности; просят не о том - пусто. На остановке маршрута «расскажи подробно» - слова поручения, а
    выступление там разошлось бы с вереницей. Чат и ТАРС отвечают текстом: их ``perform`` звучал бы у робота вслух."""
    if agent != kn.AGENTS[0] or source in kn.STOP_SOURCES:
        return ""
    return NOTE if asks(text, wake_words) or agreed(text, past, wake_words) else ""


__all__ = ["NOTE", "SEGMENTS", "agreed", "asks", "note"]
