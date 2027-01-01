"""Слова о делах на потом (``later``, ADR-0182): срок в них - слова кода, дело - слова модели (ADR-0148)."""

from __future__ import annotations

import re
from datetime import datetime, timedelta
from typing import Optional, Sequence, Tuple

from rob_box_dialog import later_events, later_meet, later_sign, later_spoken, phrases
from rob_box_dialog.later_ask import WAKE_UP, Order
from rob_box_dialog.later_deed import ACT, REMIND, TIMER, Deed
from rob_box_dialog.tools_view import rides
from rob_box_dialog.when import HOUR, MINUTE, Moment, day_words, moment_words, span_words, until_words
from rob_box_dialog.words import has_word

#: Сколько робот повторяет «каждые десять минут», если не сказали, до какого часа.
EVERY_LASTS_S = 8 * HOUR
#: Чем начинаются слова напоминания, которым двоеточие не нужно: «напомню через час про врача».
_FOR = re.compile(r"(?:про|о|об|обо|насч[её]т|для|на|под)\s", re.IGNORECASE)
#: В словах уже сказано, от кого: «Саша просил передать, что он задержится», «Пётр Сергеевич отвечает: ключи у вахтёра».
_ASKED = re.compile(r"[\w-]+(?: [\w-]+){0,2} (?:прос\w+ |отвечает: )")
#: Движение без глагола поездки (``tools_view.rides``): «веди меня в холл», «ко мне», «покрутись».
_MOVES = ("веди", "проведи", "отведи", "проводи", "вперед", "вперёд", "назад", "ко мне", "за мной", "крут", "покрут", "кружи")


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


def waiting(deed: Deed, since: Optional[datetime], now: datetime) -> str:
    """Дело до встречи: «когда придёт Маша, передам: ужин в холодильнике», «завтра, когда придёт Степаныч, напомню про отчёт»."""
    when = f"{_since_words(since, now)}, {deed.said}" if since and since > now else deed.said
    when = when if when.startswith("после ") else f"{when},"  # «после этой песни расскажу анекдот»
    if deed.kind == ACT:
        return f"{when} {deed.promise}" if deed.promise else f"{when.rstrip(',')} — {deed.text}"
    if not deed.text:
        return f"{when} {'напишу сюда' if deed.chat else 'скажу тебе'}"
    to_you = deed.mine and not _himself(deed) and deed.promise != later_meet.SAYS
    return f"{when} {deed.promise}{' тебе' if to_you else ''}{later_meet.told(deed.text)}"


def cancelled(rows: Sequence[Tuple[Deed, str]]) -> str:
    """Что отменил: ``rows`` - дело и как его назвать. Обещание робота - со словом «обещание»: «Отменил обещание: в три часа поеду в
    столовую». Без него на слух это снова обещание (робот №41, 28.12.2026: «Отменил: завтра в семь утра разбужу вас»)."""
    names = "; ".join(title for _deed, title in rows)
    promised = bool(rows) and all(deed.promise and deed.promise in title for deed, title in rows)
    key = "later.cancelled_promises" if promised and len(rows) > 1 else "later.cancelled_promise" if promised else "later.cancelled"
    return phrases.text(key, names=names)


def hint(deed: Deed, title: str) -> str:
    """Дело, названное тому, кто о нём не спрашивал: у встречи с человеком - только с кем; слова, что передать или спросить, - его тайна:
    «Такого у меня нет. Есть: когда увижу Машу — передать слова» (робот №41, 28.12.2026: ответ на «выключайся» зачитал чужое сообщение).
    Событие, условное слово и манера - как есть."""
    private = deed.meet and not deed.manner and not later_events.is_event(deed.meet) and not later_spoken.is_spoken(deed.meet)
    if not private or not deed.text:
        return title
    return f"{deed.said} — {'передать слова' if deed.kind == REMIND else 'просьба'}"


def promise_to_wait(deed: Deed, waited: str, known: bool) -> str:
    """«Запомнил»: «Когда придёт Маша, передам: ужин в холодильнике.» ``known`` - знает ли робот этого человека в лицо. О проводе он узнаёт
    по вольтам, и не сразу, а что все ушли - когда давно никого."""
    told = f"{capital(waited)}." if deed.promise or not deed.text else f"Запомнил: {waited}."
    if later_spoken.is_spoken(deed.meet):  # поехать он может, только если зовут его самого
        name = f" {phrases.text('later.word.by_name', word=later_spoken.shown(deed.said))}" if is_trip(deed) else ""
        return f"{told}{name} {phrases.text('later.word.enough')}"
    if deed.meet in (later_events.UNPLUGGED, later_events.LEFT):
        told = f"{told} {phrases.text('later.happened.slowly' if deed.meet == later_events.UNPLUGGED else 'later.happened.alone')}"
    if later_sign.is_sign(deed.meet):
        told = f"{told} {phrases.text('later.happened.far')}"
    if deed.manner:
        told = f"{told} {phrases.text('later.manner.kept')}"
    elif deed.each:
        told = f"{told} {phrases.text('later.met.enough')}"
    if known:
        return told
    return f"{told} {phrases.text('later.met.your_voice' if _himself(deed) else 'later.met.stranger')}"


def is_trip(deed: Deed) -> bool:
    """Тронется ли робот с места: такое он делает, только если позвали его самого, - «поехали!» говорят и друг другу. «Замри и не двигайся» -
    останется."""
    asked = re.sub(r"(?<!\w)не \w+", "", deed.text)
    return deed.kind == ACT and (rides(asked) or has_word(asked, _MOVES))


def _himself(deed: Deed) -> bool:
    """«Когда я вернусь»: ждём того, кто просил."""
    return bool(deed.who) and deed.meet == deed.who


def _since_words(since: datetime, now: datetime) -> str:
    """«завтра», «сегодня вечером»: с какого дня и часа ждать (``later_ask._not_before``: на четыре часа раньше обычного)."""
    usual = (since + timedelta(hours=4)).hour if since.hour else 0
    part = "" if not usual else " утром" if usual < 12 else " днём" if usual < 18 else " вечером"
    return f"{day_words(since.date(), now.date())}{part}"


def met_line(deed: Deed, name: str) -> str:
    """Что сказать при встрече: «Маша, Саша просит передать: ужин в холодильнике», «Маша здесь. Напоминаю: отдать ей книгу», «Провод
    отключили. Напоминаю: взять ключи»."""
    is_here = later_events.happened(deed.meet, deed.said) if later_events.is_event(deed.meet) else here(name)
    if not deed.text:
        return f"{is_here} {phrases.text('later.met.notice')}"
    if later_spoken.is_spoken(deed.meet):
        return f"{is_here} {on_word(deed)}"
    if deed.mine:
        said = phrases.text("later.met.remind", about=later_meet.told(deed.text))
        said = f"{deed.who}, {said[:1].lower()}{said[1:]}" if deed.who else said
        return said if _himself(deed) else f"{is_here} {said}"
    verb = "напомнить" if deed.promise == later_meet.REMINDS else "передать"
    if _ASKED.match(deed.text):  # «Саша просил передать, что он задержится», «Степаныч отвечает: у вахтёра»
        return f"{name}, {deed.text}." if name else f"{capital(deed.text)}."
    # «Саша, Саша просит…», «Саша просит передать: Саша задержится» - имя и так звучит
    asker = "" if later_meet.is_him(deed.who, (name,)) or later_meet.names_him(deed.text, deed.who) else deed.who
    asks = phrases.text("later.met.from" if asker else "later.met.asked", who=asker, verb=verb, about=later_meet.told(deed.text))
    return f"{name}, {asks if asker else asks[:1].lower() + asks[1:]}" if name else asks


def on_word(deed: Deed) -> str:
    """Что сказать на условное слово: «Напоминаю: ключи у вахтёра», а просили сказать - сами слова."""
    if deed.promise == later_meet.SAYS:
        return f"{capital(deed.text)}."
    return phrases.text("later.met.remind", about=later_meet.told(deed.text))


def met_report(deed: Deed, name: str) -> str:
    """Тому, кто просил из чата: «Маша здесь. Передал: я задержусь»."""
    key = "later.met.reminded" if deed.promise == later_meet.REMINDS else "later.met.told"
    return f"{here(name)} {phrases.text(key, about=later_meet.told(deed.text))}"


def here(name: str) -> str:
    """«Маша здесь.»; имени не знает - «Здесь кто-то есть.»"""
    return phrases.text("later.met.here", name=name) if name else phrases.text("later.met.somebody")


def done(deed: Deed, waited: str, at: datetime) -> str:
    """Сделанное при встрече - модели на вопрос «ты передал?»; ``waited`` - само дело (:func:`waiting`)."""
    if not deed.met:
        return f"не дождался: {waited}"
    if later_events.is_event(deed.met):
        return f"уже сделано в {at:%H:%M} — {waited}"
    who, answer = "имени не знаю" if deed.met == later_meet.ANYONE else deed.met, f", ответ: «{deed.answer}»" if deed.answer else ""
    return f"уже сделано в {at:%H:%M}, встретил: {who}{answer} — {waited}"


def answered(deed: Deed, words: str) -> str:
    """«Степаныч отвечает: ключи у вахтёра» - словами самого человека: пересказать их точнее код не может."""
    who = phrases.text("later.met.unknown") if deed.met == later_meet.ANYONE else deed.met
    return phrases.text("later.met.answered", name=who, words=words.strip(" ."))


def _lasts(when: Moment) -> str:
    """До каких пор повторять: «, до шести вечера» или «, восемь часов подряд»."""
    if not when.every:
        return ""
    return f", {until_words(when.until.hour, when.until.minute)}" if when.until else f", {span_words(EVERY_LASTS_S)} подряд"


def title(deed: Deed, at: datetime, now: datetime, left_s: float, left: bool = False) -> str:
    """Как назвать дело: «таймер на пять минут», «будильник завтра в семь утра», «через час напомнить: выключить духовку»,
    «через три минуты поеду в столовую». ``at`` - его срок, ``left_s`` - сколько до него; ``left`` - сказать и сколько
    осталось таймеру. Будильник - будильником: «Отменил: завтра в семь утра напомнить: пора вставать» на слух неуклюже (робот
    №41, 28.12.2026; Стапель: «лучше „Отменил будильник на семь утра“»)."""
    if deed.kind == TIMER:
        return f"{_timer(deed)} — ещё {_left(left_s)}" if left else _timer(deed)
    when = moment_words(Moment(at, deed.days, every=deed.every), now) if deed.at or deed.every else f"через {_left(left_s, True)}"
    if deed.kind == REMIND and deed.text == WAKE_UP:
        name = f"будильник {when}"
    elif deed.kind == REMIND:
        name = f"{when} напомнить{about(deed.text)}"
    else:
        name = f"{when} {deed.promise}" if deed.promise else f"{when} — {deed.text}"
    return f"{name}, следующий раз — через {_left(left_s, True)}" if left and deed.every else name


def again(deed: Deed, at: datetime, now: datetime) -> str:
    """Когда дело повторяется: «каждые десять минут», «каждый день в семь утра»; одноразовое - пусто."""
    return moment_words(Moment(at, deed.days, every=deed.every), now) if deed.every or deed.days else ""


def line(deed: Deed, key: str) -> str:
    """Что сказать в срок: ``later.now.*``, а о пропущенном - ``later.missed.*``. Узнали, кто просил, - по имени."""
    said = phrases.text(f"{key}.{deed.kind}", about=about(deed.text), what=_timer(deed) if deed.kind == TIMER else deed.text)
    return f"{deed.who}, {said[:1].lower()}{said[1:]}" if deed.who else said


def about(text: str) -> str:
    """«про врача» - как есть, «выключить духовку» - после двоеточия."""
    return f" {text}" if _FOR.match(text) else f": {text}" if text else ""


def capital(text: str) -> str:
    return text[:1].upper() + text[1:]


def _timer(deed: Deed) -> str:
    """«Таймер на минуту», «таймер для пиццы»: «Время вышло: минуту» звучало обрывком (№37, 28.12.2026)."""
    return f"таймер{_what(deed.text) or ' на ' + span_words(deed.span)}"


def _what(text: str) -> str:
    """Для чего таймер: «для пиццы» - как есть, «пицца» - в кавычках."""
    return f" {text}" if _FOR.match(text) else f" «{text}»" if text else ""


def _left(seconds: float, after: bool = False) -> str:
    """Сколько осталось - с той точностью, с какой это говорят; ``after`` - после «через»: «через одну минуту»."""
    seconds = max(1, round(seconds))
    step = 5 if seconds < 2 * MINUTE else MINUTE if seconds < 2 * HOUR else 5 * MINUTE
    return span_words(max(step, step * round(seconds / step)), left=not after)


__all__ = ["EVERY_LASTS_S", "about", "again", "answered", "capital", "done", "here", "hint", "is_trip", "line", "met_line", "met_report", "on_word",
           "promise", "promise_to_wait", "title", "waiting", "cancelled"]
