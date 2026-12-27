"""Записи кода об остановках маршрута (rob_box_project#6270): что робот там предлагал, что ответили люди и сколько
сделано по цели.

Записную книжку маршрута (``knowledge.ROUTE_NOTES_PERSON``, rob_box_project#5756 шаг 2в) код читает сам на каждой
остановке, а вела её только модель - и не всегда (стенд этажа 23.12.2026: люди ответили на пятнадцати остановках,
записаны шесть ответов, обе покупки в книжку не попали). Здесь - чего в книжке ещё нет: слова людей на открытой
остановке. Модель записала сама - слова сброшены (:func:`written`); не записала - при отъезде пишет код
(``turn.note_stop``, :func:`record`). Чистый модуль: остановка - значение, а не состояние модуля.

Книжка - не ответ человеку (rob_box_project#7152): записи не слышно, и команда из одной записи (:func:`wordless`) или
ход, где робот ничего не сказал (:func:`unheard`), оставляют того, кто ответил роботу на остановке, без слов. Что с этим
делать - вернуть модели или сказать кодом, - решает ход (``turn.reply_reason``, ``turn.reply_heard``).
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import TYPE_CHECKING, Collection, FrozenSet, Optional, Tuple

from rob_box_dialog import action_chain
from rob_box_dialog import knowledge as kn

if TYPE_CHECKING:
    from rob_box_dialog.command import Command, Goal

#: Чего на остановке не слышно: записная книжка маршрута (:data:`knowledge.PERSON_SCOPED_TOOLS` там - записи самого
#: робота, вслух о них не говорят), лицо, запросы (камера, часы) и подъезд к человеку - его исход код отдаёт модели, а
#: не говорит (``stop_move``).
_UNHEARD_TOOLS: FrozenSet[str] = frozenset((
    *kn.PERSON_SCOPED_TOOLS, *kn.INAUDIBLE_TOOLS, *kn.STOP_MOTION_TOOLS,
    *(tool for tool, cls in kn.TOOL_CLASSES.items() if cls == "query")))


@dataclass(frozen=True)
class StopNotes:
    """Открытая остановка вереницы: имя места (``""`` - робот в дороге или у места имени нет), слова людей, которых
    ещё нет в записной книжке, и счёт цели маршрута, что в ней уже отмечен (на приезде - сделанное до него). ``before`` -
    счёт на приезде: остальное сделано здесь (``turn.done_here``)."""

    place: str = ""
    words: Tuple[str, ...] = ()
    done: int = 0
    before: int = 0


def opened(place: str, done: int) -> StopNotes:
    """Робот приехал на место ``place``; по цели маршрута к этому времени сделано ``done``."""
    return StopNotes(place=place, done=done, before=done)


def heard(notes: StopNotes, text: str) -> StopNotes:
    """Человек сказал ``text``, и модель этого не записала."""
    return replace(notes, words=(*notes.words, text))


def written(notes: StopNotes, done: int) -> StopNotes:
    """Модель записала об остановке сама: сказанное до сих пор и счёт ``done`` в книжке уже есть."""
    return replace(notes, words=(), done=done)


def record(notes: StopNotes, asked: str, goal: Optional["Goal"], done: int) -> str:
    """Запись об остановке (``knowledge.ROUTE_NOTE``): «столовая: на «Предложи газету» ответили: «Давайте две.»;
    продано 2 (газета)». ``asked`` - поручение по приезде или готовая реплика остановки; ``done`` - счёт цели сейчас,
    сделанное здесь - прибавка к отмеченному. Место без имени при следующем приезде не найти («точка старта» каждый раз
    другая), без слов людей и без дела на остановке записывать нечего - ``""``."""
    words = _last_words(notes.words)
    asked = action_chain.quote(asked, kn.ROUTE_NOTE_QUOTE_MAX_CHARS)
    if not (notes.place and words and asked) or notes.place == kn.BACK_PLACE:
        return ""
    return kn.ROUTE_NOTE.format(place=notes.place, asked=asked, words=", ".join(words),
                                done=_done(goal, done - notes.done))


def wordless(cmd: "Command") -> bool:
    """Команда - одна запись в книжку (рядом может быть лицо): ни речи, ни вопроса, ни выступления, ни ``passed``. С
    чтением книжки или другим действием - не она: данные вернутся модели, об остальном говорит код."""
    if cmd.speech or cmd.ask is not None or cmd.perform is not None or cmd.passed:
        return False
    tools = {action.tool for action in cmd.actions}
    return kn.MEMORY_SAVE_TOOL in tools and tools <= {kn.MEMORY_SAVE_TOOL, *kn.INAUDIBLE_TOOLS}


def unheard(tools: Collection[str]) -> bool:
    """Из исполненного в ходе (``tools`` - имена тулов) человек не услышал ничего: робот писал и читал книжку, смотрел,
    подъезжал или менял лицо. Ничего не исполнено - судить не о чем, ``False``."""
    return bool(tools) and set(tools) <= _UNHEARD_TOOLS


def _last_words(words: Tuple[str, ...]) -> Tuple[str, ...]:
    """Слова людей цитатами, не длиннее ``ROUTE_NOTE_WORDS_MAX_CHARS`` вместе: не вошло всё - остаётся последнее
    (чем разговор кончился)."""
    kept: Tuple[str, ...] = ()
    for text in reversed(words):
        said = action_chain.quote(text, kn.ROUTE_NOTE_QUOTE_MAX_CHARS)
        if sum(map(len, kept)) + len(said) > kn.ROUTE_NOTE_WORDS_MAX_CHARS:
            break
        kept = (said, *kept) if said else kept
    return kept


def _done(goal: Optional["Goal"], count: int) -> str:
    """«; продано 2 (газета)» - сделанное на остановке по цели маршрута; нечего - ``""``."""
    if goal is None or count <= 0:
        return ""
    return kn.ROUTE_NOTE_DONE.format(verb=kn.ROUTE_NOTE_VERBS[goal.kind], count=count,
                                     item=f" ({goal.item})" if goal.item else "")


__all__ = ["StopNotes", "heard", "opened", "record", "unheard", "wordless", "written"]
