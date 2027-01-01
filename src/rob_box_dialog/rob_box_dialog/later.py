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

Вместо срока бывает встреча: «когда придёт Маша, передай ей…» (``later_meet``, ``later_wait``). Кого робот видит и слышит, говорит
диалог (:meth:`Later.met`). Или событие: «когда увидишь кошку», «когда отключу провод», «когда закончится песня» (``later_events``);
провод и музыку смотрит сам список. Условное слово - «когда я скажу вечеринка, включи музыку» (``later_spoken``) - диалог узнаёт сам, и
просьба идёт той же дорогой, что сказанная вслух (:func:`word_turn`). Чистый модуль: часы, файл и пояс даёт хост.
"""

from __future__ import annotations

import json
import threading
import time
from dataclasses import replace
from datetime import datetime, timedelta, tzinfo
from typing import Any, Callable, Dict, List, Mapping, NamedTuple, Optional, Sequence, Tuple

from rob_box_core.stt_hypotheses import NO_HYPOTHESES
from rob_box_dialog import knowledge as kn
from rob_box_dialog import later_events, later_hear, later_manner, later_meet, later_sign, later_spoken, later_wait, later_words, phrases
from rob_box_dialog.address import SOURCE_TELEGRAM, VOICE, Addressed
from rob_box_dialog.command import ToolCall
from rob_box_dialog.later_ask import CANCEL, EVERY_MIN_S, LIST, MOVE, Order, hour_on, meant, order_of
from rob_box_dialog.later_deed import ACT, REMIND, TIMER, Deed, LocalClock, Log, Shelf
from rob_box_dialog.person_names import known_person
from rob_box_dialog.reply_grammar import NAME, classify_reply
from rob_box_dialog.tools_view import camera_asked, rides
from rob_box_dialog.waypoint_names import same_word, tokens
from rob_box_dialog.when import DAY, MINUTE, Moment, names_new_year, spelled
from rob_box_dialog.words import has_word

#: Опоздали больше, с - дело пропущено: робот был выключен. Поездка через полчаса после срока уже никому не нужна.
LATE_S: Mapping[str, float] = {REMIND: 30.0 * MINUTE, TIMER: 30.0 * MINUTE, ACT: 10.0 * MINUTE}
#: О пропущенном вслух говорим только в эти часы: робота включили ночью - он ждёт утра.
AWAKE = (8, 22)
#: Столько дел робот помнит, и столько называет за раз.
MOST, TOLD = 20, 5
#: Столько после отмены повтор той же отмены - «уже отменено», а не «такого нет» со списком, с.
GONE_S = 10.0 * MINUTE
#: Сколько ждать имени в ответ на «Как тебя зовут?», с.
ANSWER_S = 60.0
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
    ``asked_at`` - во сколько просили, ``met`` - кто перед роботом, если ждали встречи (``later_meet.ANYONE`` - имени не знает), или ключ
    события (``later_events``), ``here`` - то же вслух: «Маша здесь.», «Вижу кошку.»; ``by`` - кто просил, ``report`` - чат, который ждёт
    ответа: спрашивает робот вслух, сам."""

    kind: str
    text: str
    say: str = ""
    chat: str = ""
    asked_at: str = ""
    met: str = ""
    by: str = ""
    report: str = ""
    here: str = ""

    def wire(self) -> str:
        """Событие одной строкой JSON - от владельца тула диалогу."""
        return json.dumps(self._asdict(), ensure_ascii=False)


class Planned(NamedTuple):
    """Дело списка, каким его видит ход: ``title`` - как назвать, ``again`` - когда оно повторяется («каждые десять минут»;
    одноразовое - пусто), ``text`` - слова просьбы, ``done`` - уже сделано при встрече: «ты передал?»."""

    title: str
    again: str = ""
    text: str = ""
    done: bool = False
    meet: str = ""
    manner: str = ""


def seen(deeds: Sequence[Deed], clock: LocalClock, chat: str = "", done: bool = False) -> List[Deed]:
    """Дела, о которых можно говорить с этим собеседником, по сроку: напоминание видит тот, кто его просил, дела самого робота -
    все. ``done`` - уже сделанные, а не те, что впереди."""
    return sorted((deed for deed in deeds if bool(deed.done) == done and (deed.kind == ACT or deed.chat == chat)), key=clock.due)


def titled(deed: Deed, clock: LocalClock, left: bool = False) -> str:
    """Как назвать дело сейчас (``later_words.title``)."""
    if deed.meet:
        waited = later_words.waiting(deed, clock.local(deed.since) if deed.since else None, clock.now())
        return later_words.done(deed, waited, clock.local(deed.done)) if deed.done else waited
    due = clock.due(deed)
    return later_words.title(deed, clock.local(due), clock.now(), due - clock.second(), left)


def planned(deeds: Sequence[Deed], clock: LocalClock, chat: str = "") -> Tuple[Planned, ...]:
    """Список глазами собеседника - ходу (``turn.known_plans``); следом - что робот уже сделал при встрече."""
    now = clock.now()
    ahead = [Planned(titled(deed, clock, left=True), later_words.again(deed, clock.local(clock.due(deed)), now), deed.text,
                     meet=deed.meet if deed.manner else "", manner=deed.manner)
             for deed in seen(deeds, clock, chat)]
    return (*ahead, *(Planned(titled(deed, clock), text=deed.text, done=True) for deed in seen(deeds, clock, chat, done=True)))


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
    if not due.met:
        return Addressed(due.text, kn.LATER_SOURCE, later=kn.LATER_NOTE.format(asked=due.asked_at))
    asker = f" (просит {due.by})" if due.by else " (просят из чата)" if due.report else ""
    if later_events.is_event(due.met):
        note = kn.LATER_SEEN_NOTE if later_events.is_thing(due.met) else kn.LATER_HAPPENED_NOTE
        return Addressed(due.text, kn.LATER_SOURCE, later=note.format(asked=due.asked_at, by=asker, what=due.here.rstrip(".")))
    who = kn.LATER_MET_STRANGER if due.met == later_meet.ANYONE else due.met
    note = (kn.LATER_MET_CHAT_NOTE if due.chat else kn.LATER_MET_NOTE).format(asked=due.asked_at, by=asker, who=who)
    return Addressed(due.text, kn.LATER_SOURCE, later=note, met=who)


def word_turn(deed: Deed, said: Addressed, clock: LocalClock) -> Addressed:
    """Ход по условному слову ``said``: вместо него - сама просьба, как если бы человек сказал её сейчас. Слова говорит код."""
    source = said.source if said.source == SOURCE_TELEGRAM else VOICE  # слово, а не ответ на вопрос робота
    said = replace(said, source=source, command="", hypotheses=NO_HYPOTHESES, stt_fixes=(), forward_meter=False)
    if deed.kind != ACT:
        return replace(said, text="", source=kn.LATER_SAY_SOURCE, later=later_words.on_word(deed))
    asked, asker = later_wait.asked_words(clock.local(deed.asked), clock.now()), f" (просит {deed.who})" if deed.who else ""
    return replace(said, text=deed.text, later=kn.LATER_WORD_NOTE.format(word=later_spoken.shown(deed.said), asked=asked, by=asker))


def for_chat(deed: Deed) -> bool:
    """Ответа ждут в чате, откуда просили: «когда кто-нибудь скажет „пожар“, пришли мне фото»."""
    return bool(deed.chat) and (deed.kind != ACT or camera_asked(deed.text) or has_word(deed.text, kn.LATER_TO_CHAT_STEMS))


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


class _Senses(NamedTuple):
    """Есть ли у робота сейчас ухо и глаза: выключенных он и не обещает."""

    hears: Callable[[], bool]
    sees: Callable[[], bool]

    def lack(self, order: Order) -> str:
        """Почему этого ему не дождаться: лая - без уха, поднятой руки - без глаз. Всё есть - пусто."""
        waits = order.meet.who if order.meet is not None else ""
        if later_hear.is_sound(waits) and not self.hears():
            return "later_deaf"
        return "later_blind" if later_sign.is_sign(waits) and not self.sees() else ""

    def refuses(self, reason: str) -> Reply:
        """Отказ. Чего он дождётся вместо кипящего чайника - только то, чем замечает: рук без глаз и звуков без уха не обещает."""
        if reason != "later_event":
            return _refusal(reason)
        more = (("later.waits.hand", self.sees), ("later.waits.sounds", self.hears))
        return _refusal(reason, more="".join(phrases.text(key) for key, has in more if has()))


class Later:
    """Что запланировано. ``path`` пуст - без файла; ``zone`` - пояс робота, ``steady`` - часы без скачков; ``tell`` - кому
    отдать список (``later_deed.listed``), как только он сменился, и сразу при запуске; ``charging`` - на проводе ли робот, ``playing`` -
    играет ли музыка, ``people`` - кого он знает в лицо (``None`` - не известно), ``hears`` - различает ли он звуки (``later_hear``),
    ``sees`` - видит ли поднятую руку (``later_sign``)."""

    def __init__(self, path: str = "", clock: Callable[[], float] = time.time, zone: Optional[tzinfo] = None,
                 log: Log = lambda line: None, steady: Callable[[], float] = time.monotonic,
                 tell: Callable[[str], None] = lambda deeds: None, charging: Callable[[], Optional[bool]] = lambda: None,
                 people: Callable[[], Optional[Sequence[str]]] = lambda: None,
                 playing: Callable[[], Optional[bool]] = lambda: None, hears: Callable[[], bool] = lambda: False,
                 sees: Callable[[], bool] = lambda: False) -> None:
        self._log, self._charging, self._people = log, charging, people
        self._senses = _Senses(hears, sees)
        self._own = later_events.OwnState(charging, playing, steady)
        self._time = LocalClock(clock, zone, steady)
        self._lock = threading.RLock()  # тул и часы - в разных потоках узла
        self._shelf = Shelf(path, log, tell)
        self._keep = self._shelf.keep
        self._unnamed = Unnamed()
        self._gone = Gone()  # что сняли недавно: повтор отмены - «уже отменено»

    @property
    def items(self) -> List[Deed]:
        return self._shelf.items

    def call(self, args: Mapping[str, Any], chat: str = "", who: str = "", heard: str = "") -> Reply:
        """Вызов тула: поставить, перечислить, перенести, снять. Напоминание видит тот, кто его просил, дела самого робота - все.
        ``heard`` - слова человека, ``who`` - его имя, если узнали."""
        order, refused = order_of(args, self._time.now(), heard)
        name = _introduced(heard)
        order = self._unnamed.named(order, name, str(args.get("do")), self._time.second())
        if order is None:
            return self._senses.refuses(refused)
        lacks = self._senses.lack(order)
        if lacks:
            return _refusal(lacks)
        who = who or name
        with self._lock:
            if order.do == LIST:
                return _told(seen(self.items, self._time, chat), self._time)
            return self._change(order, chat) if order.do in (CANCEL, MOVE) else self._put(order, chat, who)

    def trial(self, on: bool) -> None:
        """Проверки на роботе (e2e, стенд) начались или кончились: их дела в бой не переходят (``later_deed.Shelf.trial``)."""
        with self._lock:
            self._shelf.trial(on)

    # -- поставить, перечислить, перенести, снять --

    def _put(self, order: Order, chat: str, who: str) -> Reply:
        nameless = _needs_asker(order, who)
        if nameless:
            self._unnamed = Unnamed(order, self._time.second())
            return _refusal(nameless)
        if order.meet and later_events.already(order.meet.who, self._charging()):
            return _refusal("later_already_on" if order.meet.who == later_events.PLUGGED else "later_already_off")
        deed = _deed(order, self._time, chat, who)
        others = [old for old in self.items if not _same_deed(old, deed)]  # то же на то же время - одно дело
        if sum(not old.done for old in others) >= MOST:
            return _refusal("later_full", most=spelled(MOST))
        self._keep([*others, deed])
        self._log(_logged(deed, self._time))
        told = _promised(deed, self._time, self._people()) if deed.meet else later_words.promise(order, self._time.now())
        return Reply(True, f"{told} {phrases.text('later.unplug')}" if self._held(deed) else told)

    def _change(self, order: Order, chat: str) -> Reply:
        """Перенести или снять то, о чём речь."""
        deeds = seen(self.items, self._time, chat)
        found = meant(_dated(deeds, self._time), order) if deeds else []
        if not found and self._gone.has(order, self._time):
            return Reply(True, phrases.text("later.already_cancelled"))
        if not deeds:
            return Reply(True, phrases.text("later.nothing"))
        if not found:  # слова сообщений не звучат: рядом может быть не тот, кто просил (№41, 28.12.2026)
            return _refusal("later_no_such", names=_hints(deeds, self._time))
        if len(found) > 1 and not order.every:
            return _refusal("later_which", names=_hints(found, self._time))
        return self._move(found[0], order) if order.do == MOVE else self._cancel(found)

    def _cancel(self, deeds: Sequence[Deed]) -> Reply:
        self._keep([deed for deed in self.items if deed not in deeds])
        self._gone.note(deeds, self._time.second())
        self._log(f"⏰ [later] снято: {len(deeds)}")
        return Reply(True, later_words.cancelled([(deed, titled(deed, self._time)) for deed in deeds[:TOLD]]))

    def _move(self, deed: Deed, order: Order) -> Reply:
        if deed.meet and order.shift:  # «добавь пять минут» - до встречи срока нет
            return _refusal("later_no_time")
        fresh = _moved(deed, order, self._time)
        if self._time.due(fresh) <= self._time.second():
            return _refusal("later_past")
        self._keep([*(old for old in self.items if old is not deed), fresh])
        self._log(f"⏰ [later] перенесено: {fresh.kind} {self._time.local(self._time.due(fresh)):%d.%m %H:%M:%S}")
        return Reply(True, phrases.text("later.moved", name=titled(fresh, self._time, left=True)))

    # -- пора --

    def tick(self) -> Tuple[Due, ...]:
        """Чей срок подошёл и что переменилось у самого робота. Повторяющееся дело переходит на следующий раз, о пропущенном робот честно
        говорит. Зовут раз в секунду, и без дел тоже: иначе конец песни, что кончилась вчера, увидели бы сегодня."""
        with self._lock:
            self._follow()
            changed = [due for one in later_wait.changes(self._own, self.items) for due in self.met(one)]
            now = self._time.second()
            ripe = [deed for deed in self.items if not deed.manner and self._time.due(deed) <= now and not self._sleeps(deed, now)]
            return (*changed, *self._ripe(ripe, now)) if ripe else tuple(changed)

    def _ripe(self, deeds: Sequence[Deed], now: float) -> List[Due]:
        """Дела, чей срок ``now`` подошёл: что из них сделать - и что останется в списке."""
        told = [self._due(deed, now) for deed in deeds]
        then = [_then(deed, now, self._time, self._held(deed) and not self._missed(deed, now)) for deed in deeds]
        self._keep([*(deed for deed in self.items if deed not in deeds), *filter(None, then)])
        return list(filter(None, told))

    def met(self, person: later_wait.Seen) -> Tuple[Due, ...]:
        """Робот увидел или узнал по голосу человека (говорит диалог): дела до этой встречи. Или человек ответил ему (``person.said``)."""
        with self._lock:
            self._follow()
            items, dues = (_answered if person.said else _met)(self.items, person, self._time, self._held)
            if items != self.items:
                self._keep(items)
                self._log(f"⏰ [later] {'ответил' if person.said else 'встретил'}: {person.name or 'кто-то'}, дел {len(dues)}")
            return dues

    def _due(self, deed: Deed, now: float) -> Optional[Due]:
        if deed.meet:
            return _gave_up(deed, self._time)
        missed, again = self._missed(deed, now), _again(deed)
        if missed and again:  # следующий раз скоро - о пропущенном повторе не говорим
            return None
        key = "later.missed" if missed else "" if deed.kind == ACT else "later.now"
        if not key and self._held(deed):
            key = "later.charging_again" if again else "later.charging"
        say = later_words.line(deed, key) if key else ""
        return Due(deed.kind, deed.text, say, deed.chat, f"{self._time.local(deed.asked):%H:%M}")

    def _held(self, deed: Deed) -> bool:
        """Поездка, а робот на проводе зарядки: просили давно, рядом может никого не быть, и провод он потянет за собой."""
        return _is_ride(deed) and bool(self._charging())

    def _missed(self, deed: Deed, now: float) -> bool:
        return now - self._time.due(deed) > LATE_S.get(deed.kind, 0.0)

    def _sleeps(self, deed: Deed, now: float) -> bool:
        """О пропущенном голосом - не ночью."""
        return self._missed(deed, now) and not deed.chat and not AWAKE[0] <= self._time.local(now).hour < AWAKE[1]

    def _follow(self) -> None:
        jump = self._time.jumped()
        if abs(jump) > JUMP_S:
            self._shelf.shift(jump)


def _again(deed: Deed) -> bool:
    return bool(deed.every or deed.days)


def _is_ride(deed: Deed) -> bool:
    """Поездка, для которой нужно быть без провода; «когда отключу провод» его и ждёт."""
    return deed.kind == ACT and deed.meet != later_events.UNPLUGGED and rides(deed.text)


def _told(deeds: Sequence[Deed], clock: LocalClock) -> Reply:
    """Что запланировано - вслух."""
    if not deeds:
        return Reply(True, phrases.text("later.nothing"))
    rows = [later_words.capital(titled(deed, clock, left=True)) for deed in deeds[:TOLD]]
    more = len(deeds) - TOLD
    return Reply(True, ". ".join(rows) + (f". И ещё {spelled(more, 'одно', 'два')}." if more > 0 else "."))


class Gone:
    """Что сняли за последние :data:`GONE_S`: модель повторяет отмену из прошлого хода - «уже отменено», а не «такого нет» со списком."""

    def __init__(self) -> None:
        self._rows: List[Tuple[float, Deed]] = []

    def note(self, deeds: Sequence[Deed], now: float) -> None:
        self._rows = [*self._rows, *((now, deed) for deed in deeds)]

    def has(self, order: Order, clock: LocalClock) -> bool:
        """Это о только что снятом."""
        now = clock.second()
        self._rows = [(at, deed) for at, deed in self._rows if now - at < GONE_S]
        return order.do == CANCEL and bool(self._rows) and bool(meant(_dated([deed for _at, deed in self._rows], clock), order))


def _dated(deeds: Sequence[Deed], clock: LocalClock) -> List[Tuple[Deed, datetime]]:
    """Дела со сроками - для :func:`later_ask.meant`."""
    return [(deed, clock.local(clock.due(deed))) for deed in deeds]


def _hints(deeds: Sequence[Deed], clock: LocalClock) -> str:
    """Какие дела есть - когда о них не спрашивали («такого нет», «о каком речь?»): у дела до встречи с человеком - только с кем, без слов,
    что передать (``later_words.hint``)."""
    return "; ".join(later_words.hint(deed, titled(deed, clock)) for deed in deeds[:TOLD])


def _logged(deed: Deed, clock: LocalClock) -> str:
    at = clock.local(clock.due(deed))
    until = f"до встречи «{deed.meet}», ждать до" if deed.meet else "в"
    return f"⏰ [later] {deed.kind} {until} {at:%d.%m %H:%M:%S} повтор={deed.days or deed.every or '-'} {deed.chat or 'голос'}"


def _promised(deed: Deed, clock: LocalClock, people: Optional[Sequence[str]]) -> str:
    """«Когда придёт Маша, передам: …» - и честно, если в лицо робот её не знает."""
    known = deed.meet.startswith(later_meet.ANYONE) or people is None or known_person(deed.meet, people)
    return later_words.promise_to_wait(deed, titled(deed, clock), known)


def _met(items: Sequence[Deed], person: later_wait.Seen, clock: LocalClock, held: Callable[[Deed], bool]) -> Tuple[List[Deed], Tuple[Due, ...]]:
    """Список после встречи и дела, что дождались."""
    now = clock.second()
    ripe = [deed for deed in items if later_wait.is_time(deed, person, now)]
    dues = tuple(due for deed in ripe for due in _at_meeting(deed, person.name, clock, held(deed)))
    stuck = [later_wait.held(deed, now) for deed in ripe if not deed.each and held(deed)]
    return [*(later_wait.after(deed, person, now) if deed in ripe else deed for deed in items), *stuck], dues


def _answered(items: Sequence[Deed], person: later_wait.Seen, clock: LocalClock, _held: Any) -> Tuple[List[Deed], Tuple[Due, ...]]:
    """«Спроси у Степаныча, где ключи» - «у вахтёра»: ответ - в чат, откуда просили, или тому, кто просил, когда он придёт. Кто просил, робот
    не знает - скажет на «что он ответил?»."""
    deed = later_wait.asked_of(items, person, clock.second())
    if deed is None:
        return list(items), ()
    words = later_words.answered(deed, person.said)
    kept = [one._replace(answer=person.said) if one is deed else one for one in items]
    if deed.chat:
        return kept, (Due(REMIND, deed.text, f"{words}.", deed.chat, met=deed.met),)
    himself = later_meet.is_him(deed.who, (deed.met,))
    return kept if himself or not deed.who else [*kept, later_wait.relay(deed, words, clock.second())], ()


def _at_meeting(deed: Deed, name: str, clock: LocalClock, held: bool) -> Tuple[Due, ...]:
    """Дождался: просьбу исполняет модель, слова говорит код. Просили из чата - туда уходит и отчёт."""
    if deed.manner:
        said = later_manner.greeting(deed.manner, name)  # здоровается код: сохранённые слова не исполняются как просьба
        return (Due(REMIND, "", say=said),) if said else ()
    asked, event = later_wait.asked_words(clock.local(deed.asked), clock.now()), later_events.is_event(deed.meet)
    here = later_events.happened(deed.meet, deed.said) if event else later_words.here(name)
    due = Due(deed.kind, deed.text, chat=deed.chat, asked_at=asked, met=name or later_meet.ANYONE, by=deed.who, here=here)
    if deed.kind == ACT and deed.chat and not event and later_meet.asks(deed.text):  # чат ответа не услышит: спрашивает сам робот
        due = due._replace(chat="", report=deed.chat)
    if deed.kind == ACT:
        return (due._replace(say=later_words.line(deed, "later.charging")) if held else due,)
    said = due._replace(say=later_words.met_line(deed, name))
    if not deed.chat or deed.mine or not deed.text:
        return (said,)
    return said._replace(chat=""), due._replace(say=later_words.met_report(deed, name))


def _gave_up(deed: Deed, clock: LocalClock) -> Optional[Due]:
    """Не дождался - так и пишет в чат; вслух сказать об этом некому. Сделанное просто пора забыть."""
    if deed.done or not deed.chat:
        return None
    key = "later.met.gave_up" if deed.until - deed.asked > later_wait.HELD_S else "later.charging_gave_up"
    return Due(deed.kind, deed.text, phrases.text(key, what=titled(deed, clock)), deed.chat)


class Unnamed(NamedTuple):
    """Просьба, которой не хватило имени просящего. На «От кого передать?» - «Саша» модель пересказывает её: «ты задержишься, от Саши» (3 из
    6, сухой стенд 28.12.2026), а записать надо прежнюю."""

    order: Optional[Order] = None
    at: float = 0.0

    def named(self, order: Optional[Order], name: str, do: str, now: float) -> Optional[Order]:
        """Прежняя просьба, если именем ответили сразу; иначе - новая. Новая и тогда, когда имя в ней уже к месту: «Саша задержится»."""
        if self.order is None or not name or do not in (REMIND, ACT) or now - self.at >= ANSWER_S:
            return order
        named = order is not None and later_meet.names_him(order.text, name) and not order.own and not later_meet.retold(order.text)
        return order if named else self.order


def _introduced(heard: str) -> str:
    """Как просящий назвал себя: ответ на «Как тебя зовут?» (он без имени робота) - и сама просьба, если в ней есть «это я, Саша»."""
    reply = classify_reply(heard, wake_words=())
    return reply.name if reply is not None and reply.kind == NAME else ""


def _needs_asker(order: Order, who: str) -> str:
    """Без имени просящего ``who`` не обойтись: «когда я вернусь» - кого ждать, «передай, что я задержусь» - от кого."""
    if order.meet is None or who:
        return ""
    if order.meet.me:
        return "later_who_you"
    return "later_from_whom" if order.own else ""


def _deed(order: Order, clock: LocalClock, chat: str, who: str) -> Deed:
    """Дело по просьбе: назвали час - местным временем, сказали «через» или «каждые» - секундой, назвали человека - до встречи."""
    when, now = order.when, clock.second()
    if order.meet is not None:
        text = order.own if order.own and not later_meet.names_him(order.text, who) else order.text  # «Саша задержится» - понятно и так
        deed = Deed(order.do, text, order.promise, chat=chat, who=who, asked=now, mine=order.mine, manner=order.manner)
        return later_wait.waiting(deed, order.meet, clock.second_of(order.since) if order.since else None, now)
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
        same = order._replace(do=deed.kind, text=deed.text, promise=deed.promise, when=when, mine=deed.mine)
        return _deed(same, clock, deed.chat, deed.who)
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


def _then(deed: Deed, now: float, clock: LocalClock, held: bool) -> Optional[Deed]:
    """Что с делом после срока: следующий раз - или поездка ждёт, пока отключат провод."""
    fresh = _next(deed, now, clock)
    return later_wait.held(deed, now) if fresh is None and held and not _again(deed) else fresh


def _next(deed: Deed, now: float, clock: LocalClock) -> Optional[Deed]:
    """Оно же в следующий раз; одноразовому следующего нет, «каждые десять минут» - пока не вышло время. Не дождался встречи - помнит об
    этом ещё сутки."""
    if deed.meet:
        return None if deed.done or deed.each else deed._replace(done=now)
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
    """Просят то же и на то же время: «завтра в семь» дважды - один будильник; «когда придёт Маша» дважды - одно дело. У условного слова
    просьба одна, последняя: «вечеринка» значит то, что сказали о ней теперь."""
    if new.manner or old.manner:
        return _same_manner(old, new)
    if later_spoken.same(old.meet, new.meet):
        return not old.done and (old.kind == new.kind == ACT or old.chat == new.chat)
    if old.done or old.meet or new.meet:
        return not old.done and (old.kind, old.text, old.chat, old.meet) == (new.kind, new.text, new.chat, new.meet)
    if (old.kind, old.text, old.chat, old.every, old.days) != (new.kind, new.text, new.chat, new.every, new.days):
        return False
    return old.at == new.at and bool(new.at or new.every)


def _same_manner(old: Deed, new: Deed) -> bool:
    """Манера с одним человеком одна, последняя: «на английском» вместо «на китайском»."""
    return bool(new.manner and old.manner) and later_meet.is_him(old.meet, (new.meet,))


def _refusal(reason: str, **slots: Any) -> Reply:
    return Reply(False, phrases.text(f"later.refused.{reason}", **slots), reason)


__all__ = ["ACT", "CANCEL", "Deed", "Due", "LIST", "Later", "MOST", "MOVE", "Order", "Planned", "REMIND", "Reply", "TIMER",
           "before_trip", "due_turn", "for_chat", "heard", "order_of", "planned", "put_off", "seen", "titled", "word_turn"]
