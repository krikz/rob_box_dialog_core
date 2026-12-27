"""Дела на потом: «через пять минут поезжай в столовую», «напомни через час выключить духовку», «поставь таймер» (ADR-0182).

Живая модель 27.12.2026 (сухой стенд, по 12 ответов): на «через пять минут поезжай в столовую» 10-11 раз робот обещал словами
и ничего не делал, на «каждые десять минут объезжай этаж» 10 раз ехал сразу, на «поставь таймер» - «не умею».

Список дел (:class:`Later`) ведёт владелец тула ``knowledge.LATER_TOOL``: ставит, снимает, перечисляет и раз в секунду смотрит,
чей срок подошёл (:meth:`Later.tick`). Срок считает код из слов модели (``later_ask``, ``when``), и он же говорит, на когда
поставлено (``later_words``, ADR-0148). Список лежит в файле (``later_deed``): перезапуск его не теряет.

Дело в срок - ход диалога (:func:`due_turn`): напоминание говорит код, просьбу исполняет модель теми же тулами, что и сразу, -
«через пять минут поезжай в столовую» через пять минут станет «поезжай в столовую». Стоит робот на проводе зарядки - сам он не
тронется и скажет почему (:meth:`Later._held`). Что запланировано, ход видит всегда
(:func:`planned`): иначе на «хватит, больше не объезжай, отмени» робот останавливал поездку, а через десять минут ехал снова.
Чистый модуль: часы, файл и пояс даёт хост.
"""

from __future__ import annotations

import json
import threading
import time
from datetime import datetime, timedelta, tzinfo
from typing import Any, Callable, Dict, List, Mapping, NamedTuple, Optional, Sequence, Tuple

from rob_box_dialog import knowledge as kn
from rob_box_dialog import later_words, phrases
from rob_box_dialog.address import Addressed
from rob_box_dialog.command import ToolCall
from rob_box_dialog.later_ask import CANCEL, EVERY_MIN_S, LIST, MOVE, Order, hour_on, meant, order_of
from rob_box_dialog.later_deed import ACT, REMIND, TIMER, Deed, LocalClock, Log, Shelf
from rob_box_dialog.tools_view import rides
from rob_box_dialog.waypoint_names import same_word, tokens
from rob_box_dialog.when import DAY, MINUTE, Moment, names_new_year, spelled
from rob_box_dialog.words import has_word

#: Опоздали больше, с - дело пропущено: робот был выключен. Поездка через полчаса после срока уже никому не нужна.
LATE_S: Mapping[str, float] = {REMIND: 30.0 * MINUTE, TIMER: 30.0 * MINUTE, ACT: 10.0 * MINUTE}
#: О пропущенном вслух говорим только в эти часы: робота включили ночью - он ждёт утра.
AWAKE = (8, 22)
#: Столько дел робот помнит, и столько называет за раз.
MOST, TOLD = 20, 5
#: Часы прыгнули (робот узнал время из сети) - сроки «через» прыгают вместе с ними.
JUMP_S = 5.0


class Reply(NamedTuple):
    """Ответ тула: сделано ли, фраза человеку и причина отказа."""

    done: bool
    said: str
    reason: str = ""

    def data(self) -> Dict[str, Any]:
        """Данные результата тула: фразу строит код по ``summary``."""
        status = {"status": "done"} if self.done else {"status": "rejected", "reason": self.reason}
        return {**status, "summary": self.said}


class Due(NamedTuple):
    """Дело, чей срок подошёл: ``say`` - готовая фраза (напоминание, таймер, пропущенное), пусто - просьбу исполняет модель;
    ``asked_at`` - во сколько просили."""

    kind: str
    text: str
    say: str = ""
    chat: str = ""
    asked_at: str = ""

    def wire(self) -> str:
        """Событие одной строкой JSON - от владельца тула диалогу."""
        return json.dumps(self._asdict(), ensure_ascii=False)


class Planned(NamedTuple):
    """Дело списка, каким его видит ход: ``title`` - как назвать, ``again`` - когда оно повторяется («каждые десять минут»;
    одноразовое - пусто), ``text`` - слова просьбы."""

    title: str
    again: str = ""
    text: str = ""


def seen(deeds: Sequence[Deed], clock: LocalClock, chat: str = "") -> List[Deed]:
    """Дела, о которых можно говорить с этим собеседником, по сроку: напоминание видит тот, кто его просил, дела самого робота -
    все."""
    return sorted((deed for deed in deeds if deed.kind == ACT or deed.chat == chat), key=clock.due)


def titled(deed: Deed, clock: LocalClock, left: bool = False) -> str:
    """Как назвать дело сейчас (``later_words.title``)."""
    due = clock.due(deed)
    return later_words.title(deed, clock.local(due), clock.now(), due - clock.second(), left)


def planned(deeds: Sequence[Deed], clock: LocalClock, chat: str = "") -> Tuple[Planned, ...]:
    """Список глазами собеседника - ходу (``turn.known_plans``)."""
    now = clock.now()
    return tuple(Planned(titled(deed, clock, left=True), later_words.again(deed, clock.local(clock.due(deed)), now), deed.text)
                 for deed in seen(deeds, clock, chat))


def heard(line: Any) -> Optional[Due]:
    """Событие из :meth:`Due.wire`; не разобралось - ``None``."""
    try:
        data = json.loads(line)
        due = Due(**{name: str(data.get(name) or "") for name in Due._fields})
    except (TypeError, ValueError, AttributeError):
        return None
    return due if due.say or due.text else None


def due_turn(due: Due) -> Addressed:
    """Ход диалога по делу в срок: напоминание говорит код (``knowledge.LATER_SAY_SOURCE``), просьба - слова человека с
    пометкой, что её дали раньше (``knowledge.LATER_SOURCE``)."""
    if due.say:
        return Addressed("", kn.LATER_SAY_SOURCE, later=due.say)
    return Addressed(due.text, kn.LATER_SOURCE, later=kn.LATER_NOTE.format(asked=due.asked_at))


def put_off(actions: Sequence[ToolCall], said: str = "") -> Tuple[ToolCall, ...]:
    """Что та же команда уже отложила, а делает и сразу. Поездка: «постой в холле десять минут и вернись» - холл, «через десять минут
    вернись на точку старта» и точка старта ещё раз (2 ответа из 12, сухой стенд 27.12.2026). Музыка: «в новый год включи музыку и
    поздравь всех» (``said`` - слова человека) - дело на праздник и музыка сейчас (2 из 6)."""
    festive = names_new_year(said) and any(has_word(what, kn.TOOL_GROUPS["music"].stems) for what in _acts(actions))
    return tuple(call for number, call in enumerate(actions)
                 if festive and call.tool in kn.MUSIC_STARTING_TOOLS or _goes_later(call, _acts(actions[:number])))


def _acts(actions: Sequence[ToolCall]) -> List[str]:
    """Просьбы команды, отложенные роботу."""
    return [str(call.args.get("what") or "") for call in actions if call.tool == kn.LATER_TOOL and call.args.get("do") == ACT]


def _goes_later(call: ToolCall, asked: Sequence[str]) -> bool:
    """Поездка в то же место, куда просьба ``asked`` везёт потом."""
    place = tokens(str(call.args.get(kn.WAYPOINT_ARG) or "")) if call.tool == kn.TRIP_OFFER_TOOL else ()
    return bool(place) and any(all(any(same_word(word, one) for one in tokens(what)) for word in place) for what in asked)


def before_trip(actions: Sequence[ToolCall]) -> Tuple[ToolCall, ...]:
    """Дела команды с поездкой, которые ставят сразу: «поставь таймер на пять минут и поезжай в столовую» - таймер идёт уже
    сейчас, а не с приезда, и не пропадёт, если робот не доедет. Просьба после поездки («постой в холле десять минут и вернись»)
    остаётся её шагом: срок - с приезда."""
    rode, out = False, []
    for call in actions:
        rode = rode or call.tool in kn.CHAIN_TRIP_TOOLS
        if call.tool == kn.LATER_TOOL and not (rode and call.args.get("do") == ACT):
            out.append(call)
    return tuple(out)


class Later:
    """Что запланировано. ``path`` пуст - без файла; ``zone`` - пояс робота, ``steady`` - часы без скачков; ``tell`` - кому
    отдать список (``later_deed.listed``), как только он сменился, и сразу при запуске; ``charging`` - на проводе ли робот."""

    def __init__(self, path: str = "", clock: Callable[[], float] = time.time, zone: Optional[tzinfo] = None,
                 log: Log = lambda line: None, steady: Callable[[], float] = time.monotonic,
                 tell: Callable[[str], None] = lambda deeds: None, charging: Callable[[], bool] = lambda: False) -> None:
        self._log, self._charging = log, charging
        self._time = LocalClock(clock, zone, steady)
        self._lock = threading.RLock()  # тул и часы - в разных потоках узла
        self._shelf = Shelf(path, log, tell)
        self._keep = self._shelf.keep

    @property
    def items(self) -> List[Deed]:
        return self._shelf.items

    def call(self, args: Mapping[str, Any], chat: str = "", who: str = "", heard: str = "") -> Reply:
        """Вызов тула: поставить, перечислить, перенести, снять. Напоминание видит тот, кто его просил, дела самого робота - все.
        ``heard`` - слова человека, ``who`` - его имя, если узнали."""
        order, refused = order_of(args, self._time.now(), heard)
        if order is None:
            return _refusal(refused)
        with self._lock:
            if order.do == LIST:
                return self._told(chat)
            return self._change(order, chat) if order.do in (CANCEL, MOVE) else self._put(order, chat, who)

    def trial(self, on: bool) -> None:
        """Проверки на роботе (e2e, стенд) начались или кончились: их дела в бой не переходят (``later_deed.Shelf.trial``)."""
        with self._lock:
            self._shelf.trial(on)

    # -- поставить, перечислить, перенести, снять --

    def _put(self, order: Order, chat: str, who: str) -> Reply:
        deed = _deed(order, self._time, chat, who)
        others = [old for old in self.items if not _same_deed(old, deed)]  # то же на то же время - одно дело
        if len(others) >= MOST:
            return _refusal("later_full", most=spelled(MOST))
        self._keep([*others, deed])
        at = self._time.local(self._time.due(deed))
        self._log(f"⏰ [later] {deed.kind} {at:%d.%m %H:%M:%S} повтор={deed.days or deed.every or '-'} {deed.chat or 'голос'}")
        told = later_words.promise(order, self._time.now())
        return Reply(True, f"{told} {phrases.text('later.unplug')}" if self._held(deed) else told)

    def _told(self, chat: str) -> Reply:
        deeds = seen(self.items, self._time, chat)
        if not deeds:
            return Reply(True, phrases.text("later.nothing"))
        rows = [later_words.capital(titled(deed, self._time, left=True)) for deed in deeds[:TOLD]]
        more = len(deeds) - TOLD
        return Reply(True, ". ".join(rows) + (f". И ещё {spelled(more, 'одно', 'два')}." if more > 0 else "."))

    def _change(self, order: Order, chat: str) -> Reply:
        """Перенести или снять то, о чём речь."""
        deeds = seen(self.items, self._time, chat)
        if not deeds:
            return Reply(True, phrases.text("later.nothing"))
        found = meant([(deed, self._time.local(self._time.due(deed))) for deed in deeds], order)
        names = "; ".join(titled(deed, self._time) for deed in (found or deeds)[:TOLD])
        if not found:
            return _refusal("later_no_such", names=names)
        if len(found) > 1 and not order.every:
            return _refusal("later_which", names=names)
        return self._move(found[0], order) if order.do == MOVE else self._cancel(found, names)

    def _cancel(self, deeds: Sequence[Deed], names: str) -> Reply:
        self._keep([deed for deed in self.items if deed not in deeds])
        self._log(f"⏰ [later] снято: {len(deeds)}")
        return Reply(True, phrases.text("later.cancelled", names=names))

    def _move(self, deed: Deed, order: Order) -> Reply:
        fresh = _moved(deed, order, self._time)
        if self._time.due(fresh) <= self._time.second():
            return _refusal("later_past")
        self._keep([*(old for old in self.items if old is not deed), fresh])
        self._log(f"⏰ [later] перенесено: {fresh.kind} {self._time.local(self._time.due(fresh)):%d.%m %H:%M:%S}")
        return Reply(True, phrases.text("later.moved", name=titled(fresh, self._time, left=True)))

    # -- пора --

    def tick(self) -> Tuple[Due, ...]:
        """Чей срок подошёл. Повторяющееся дело переходит на следующий раз, о пропущенном робот честно говорит."""
        with self._lock:
            self._follow()
            now = self._time.second()
            ripe = [deed for deed in self.items if self._time.due(deed) <= now and not self._sleeps(deed, now)]
            if not ripe:
                return ()
            told = [due for due in (self._due(deed, now) for deed in ripe) if due]
            again = [new for new in (_next(deed, now, self._time) for deed in ripe) if new]
            self._keep([deed for deed in self.items if deed not in ripe] + again)
            return tuple(told)

    def _due(self, deed: Deed, now: float) -> Optional[Due]:
        missed, again = self._missed(deed, now), bool(deed.every or deed.days)
        if missed and again:  # следующий раз скоро - о пропущенном повторе не говорим
            return None
        key = "later.missed" if missed else "" if deed.kind == ACT else "later.now"
        if not key and self._held(deed):
            key = "later.charging_again" if again else "later.charging"
        say = later_words.line(deed, key) if key else ""
        return Due(deed.kind, deed.text, say, deed.chat, f"{self._time.local(deed.asked):%H:%M}")

    def _held(self, deed: Deed) -> bool:
        """Поездка, а робот на проводе зарядки: просили давно, рядом может никого не быть, и провод он потянет за собой."""
        return deed.kind == ACT and rides(deed.text) and self._charging()

    def _missed(self, deed: Deed, now: float) -> bool:
        return now - self._time.due(deed) > LATE_S.get(deed.kind, 0.0)

    def _sleeps(self, deed: Deed, now: float) -> bool:
        """О пропущенном голосом - не ночью."""
        return self._missed(deed, now) and not deed.chat and not AWAKE[0] <= self._time.local(now).hour < AWAKE[1]

    def _follow(self) -> None:
        jump = self._time.jumped()
        if abs(jump) > JUMP_S:
            self._shelf.shift(jump)


def _deed(order: Order, clock: LocalClock, chat: str, who: str) -> Deed:
    """Дело по просьбе: назвали час - местным временем, сказали «через» или «каждые» - секундой."""
    when, now = order.when, clock.second()
    assert when is not None
    wait = when.every or when.after
    named = not wait or (not when.every and when.after >= DAY)
    span = (when.after or round(clock.second_of(when.at) - now)) if order.do == TIMER else 0
    return Deed(order.do, order.text, order.promise, due=0.0 if named else now + wait,
                at=when.at.isoformat(timespec="minutes") if named else "", days=when.days, every=when.every,
                until=_last(when, clock), span=span, chat=chat, who=who, asked=now)


def _moved(deed: Deed, order: Order, clock: LocalClock) -> Deed:
    """То же дело с новым сроком: названным или сдвинутым («добавь ещё пять минут»)."""
    if not order.shift:
        when = _same_day(deed, order, clock) if order.when and order.hour and deed.at else order.when
        return _deed(order._replace(do=deed.kind, text=deed.text, promise=deed.promise, when=when), clock, deed.chat, deed.who)
    if deed.every:
        every = max(EVERY_MIN_S, deed.every + order.shift)
        return deed._replace(every=every, due=clock.second() + every)
    if deed.at:
        at = datetime.fromisoformat(deed.at) + timedelta(seconds=order.shift)
        return deed._replace(at=at.isoformat(timespec="minutes"))
    return deed._replace(due=deed.due + order.shift, span=deed.span + order.shift if deed.kind == TIMER else 0)


def _same_day(deed: Deed, order: Order, clock: LocalClock) -> Moment:
    """Назвали другой час, а не день: день и дни повтора - прежние. Повтору сегодня уже поздно - со следующего раза; одноразовому -
    ближайший такой час."""
    assert order.when is not None
    at = hour_on(order.hour, datetime.fromisoformat(deed.at))
    while at and deed.days and (str(at.weekday()) not in deed.days or at <= clock.now()):
        at += timedelta(days=1)
    return order.when._replace(at=at if at and at > clock.now() else order.when.at, days=deed.days)


def _last(when: Moment, clock: LocalClock) -> float:
    """До какой секунды повторять «каждые десять минут»."""
    if not when.every:
        return 0.0
    return clock.second_of(when.until) if when.until else clock.second() + later_words.EVERY_LASTS_S


def _next(deed: Deed, now: float, clock: LocalClock) -> Optional[Deed]:
    """Оно же в следующий раз; одноразовому следующего нет, «каждые десять минут» - пока не вышло время."""
    if deed.every:
        due = max(deed.due + deed.every, now + min(deed.every, MINUTE))  # робот стоял выключенным - не всё разом
        return deed._replace(due=due) if due <= deed.until else None
    if not deed.days:
        return None
    at = datetime.fromisoformat(deed.at) + timedelta(days=1)
    while str(at.weekday()) not in deed.days or clock.second_of(at) <= now:
        at += timedelta(days=1)
    return deed._replace(at=at.isoformat(timespec="minutes"))


def _same_deed(old: Deed, new: Deed) -> bool:
    """Просят то же и на то же время: «завтра в семь» дважды - один будильник."""
    if (old.kind, old.text, old.chat, old.every, old.days) != (new.kind, new.text, new.chat, new.every, new.days):
        return False
    return old.at == new.at and bool(new.at or new.every)


def _refusal(reason: str, **slots: Any) -> Reply:
    return Reply(False, phrases.text(f"later.refused.{reason}", **slots), reason)


__all__ = ["ACT", "CANCEL", "Deed", "Due", "LIST", "Later", "MOST", "MOVE", "Order", "Planned", "REMIND", "Reply", "TIMER",
           "before_trip", "due_turn", "heard", "order_of", "planned", "put_off", "seen", "titled"]
