"""Слова о делах на потом (``later``, ADR-0182): срок в них - слова кода, дело - слова модели (ADR-0148)."""

from __future__ import annotations

import re
from datetime import datetime

from rob_box_dialog import phrases
from rob_box_dialog.later_ask import Order
from rob_box_dialog.later_deed import REMIND, TIMER, Deed
from rob_box_dialog.when import HOUR, MINUTE, Moment, moment_words, span_words, until_words

#: Сколько робот повторяет «каждые десять минут», если не сказали, до какого часа.
EVERY_LASTS_S = 8 * HOUR
#: Чем начинаются слова напоминания, которым двоеточие не нужно: «напомню через час про врача».
_FOR = re.compile(r"(?:про|о|об|обо|насч[её]т|для|на|под)\s", re.IGNORECASE)


def promise(order: Order, now: datetime) -> str:
    """«Поставил»: «Через пять минут поеду в столовую.», «Напомню завтра в семь утра: пора вставать.»"""
    when = order.when
    assert when is not None
    said, lasts, again = moment_words(when, now), _lasts(when), bool(when.every or when.days)
    if order.do == TIMER:
        return phrases.text("later.timer", what=_what(order.text), span=span_words(when.after))
    if order.do == REMIND:
        return phrases.text("later.remind_again" if again else "later.remind", when=said, about=about(order.text), lasts=lasts)
    if order.promise:
        told = phrases.text("later.act", when=capital(said), what=order.promise, lasts=lasts)
    else:
        told = phrases.text("later.act_plain", when=said, what=order.text, lasts=lasts)
    return f"{told} {phrases.text('later.enough')}" if again else told


def _lasts(when: Moment) -> str:
    """До каких пор повторять: «, до шести вечера» или «, восемь часов подряд»."""
    if not when.every:
        return ""
    return f", {until_words(when.until.hour, when.until.minute)}" if when.until else f", {span_words(EVERY_LASTS_S)} подряд"


def title(deed: Deed, at: datetime, now: datetime, left_s: float, left: bool = False) -> str:
    """Как назвать дело: «таймер на пять минут», «завтра в семь утра напомнить: пора вставать», «через три минуты поеду в
    столовую». ``at`` - его срок, ``left_s`` - сколько до него; ``left`` - сказать и сколько осталось таймеру."""
    if deed.kind == TIMER:
        name = f"таймер{_what(deed.text) or ' на ' + span_words(deed.span)}"
        return f"{name} — ещё {_left(left_s)}" if left else name
    when = moment_words(Moment(at, deed.days, every=deed.every), now) if deed.at or deed.every else f"через {_left(left_s, True)}"
    if deed.kind == REMIND:
        name = f"{when} напомнить{about(deed.text)}"
    else:
        name = f"{when} {deed.promise}" if deed.promise else f"{when} — {deed.text}"
    return f"{name}, следующий раз — через {_left(left_s, True)}" if left and deed.every else name


def again(deed: Deed, at: datetime, now: datetime) -> str:
    """Когда дело повторяется: «каждые десять минут», «каждый день в семь утра»; одноразовое - пусто."""
    return moment_words(Moment(at, deed.days, every=deed.every), now) if deed.every or deed.days else ""


def line(deed: Deed, key: str) -> str:
    """Что сказать в срок: ``later.now.*``, а о пропущенном - ``later.missed.*``. Узнали, кто просил, - по имени."""
    said = phrases.text(f"{key}.{deed.kind}", about=about(deed.text), what=deed.text or span_words(deed.span))
    return f"{deed.who}, {said[:1].lower()}{said[1:]}" if deed.who else said


def about(text: str) -> str:
    """«про врача» - как есть, «выключить духовку» - после двоеточия."""
    return f" {text}" if _FOR.match(text) else f": {text}" if text else ""


def capital(text: str) -> str:
    return text[:1].upper() + text[1:]


def _what(text: str) -> str:
    """Для чего таймер: «для пиццы» - как есть, «пицца» - в кавычках."""
    return f" {text}" if _FOR.match(text) else f" «{text}»" if text else ""


def _left(seconds: float, after: bool = False) -> str:
    """Сколько осталось - с той точностью, с какой это говорят; ``after`` - после «через»: «через одну минуту»."""
    seconds = max(1, round(seconds))
    step = 5 if seconds < 2 * MINUTE else MINUTE if seconds < 2 * HOUR else 5 * MINUTE
    return span_words(max(step, step * round(seconds / step)), left=not after)


__all__ = ["EVERY_LASTS_S", "about", "again", "capital", "line", "promise", "title"]
