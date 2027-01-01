"""Дело до встречи (``later``, ADR-0182): сколько ждать, тот ли это человек и что с делом потом.

Кого робот видит и слышит, рассказывает диалог (:class:`Seen`, ``rob_box_dialog_host.meet_watch``) - раз в несколько секунд, пока
человек рядом. «Когда я вернусь» - это уходил и вернулся: без :data:`BACK_S` отсутствия робот напомнил бы сразу, глядя на того, кто
просит. «Когда кто-нибудь придёт» - никого не было и появился.
"""

from __future__ import annotations

import json
from datetime import datetime
from typing import Any, List, NamedTuple, Optional, Sequence, Tuple

from rob_box_dialog import later_hear, later_manner
from rob_box_dialog.later_deed import ACT, REMIND, Deed
from rob_box_dialog.later_events import FREE, LEFT, LEFT_S, UNPLUGGED, OwnState, is_event, is_thing
from rob_box_dialog.later_meet import ANYONE, TELLS, Meeting, is_him
from rob_box_dialog.later_spoken import KEPT_S, is_spoken
from rob_box_dialog.when import DAY, MINUTE

#: Сколько ждать встречи.
WAIT_S = 7 * DAY
#: Сколько перед встречей человека не должно быть видно: вернулся; пришёл кто угодно; пришёл ещё раз («каждый раз, когда придёт Маша»).
BACK_S, NOBODY_S, AGAIN_S = 2 * MINUTE, MINUTE, 10 * MINUTE
#: ...а провод и музыка (``later_events.OwnState``) просто переменились: до просьбы было наоборот.
CHANGE_S = 1
#: Пока человек рядом, о нём говорят раз за разом, а часы у диалога и у списка разные: началась встреча не позже чем через столько
#: после прошлого раза - это она и есть, с.
SAME_S = 1.0
#: Поездка подошла, а робот на зарядке: столько он ждёт, пока отключат провод.
HELD_S = 15 * MINUTE
#: Сколько после вопроса слова человека ещё ответ на него.
ANSWER_S = 3 * MINUTE


class Seen(NamedTuple):
    """Кто перед роботом: ``name`` - имя (не узнан - пусто) или ключ события (``later_events``), ``aliases`` - клички, ``away`` - сколько
    секунд его не было до этого (не видел ни разу - сколько робот смотрит), ``here`` - сколько он уже здесь. Кличку ему самому не говорят (ADR-0164). ``said`` - что он ответил,
    когда робот спросил его по чужой просьбе. ``place`` - где он в кадре, от -1 слева до 1 справа: чья рука поднята; не знаем - ``None``."""

    name: str = ""
    aliases: Tuple[str, ...] = ()
    away: float = 0.0
    here: float = 0.0
    said: str = ""
    place: Optional[float] = None

    def wire(self) -> str:
        """Одной строкой JSON - от диалога владельцу списка."""
        return json.dumps(self._asdict(), ensure_ascii=False)


def seen_of(line: Any) -> Optional[Seen]:
    """Из :meth:`Seen.wire`; не разобралось - ``None``."""
    try:
        data = json.loads(line)
        place = data.get("place")
        return Seen(str(data["name"]), tuple(str(alias) for alias in data["aliases"]), float(data["away"]), float(data["here"]),
                    str(data.get("said") or ""), None if place is None else float(place))
    except (AttributeError, TypeError, ValueError, KeyError):
        return None


def waiting(deed: Deed, met: Meeting, since: Optional[float], now: float) -> Deed:
    """Дело - до встречи ``met``: ``since`` - не раньше этой секунды («завтра, когда придёт Степаныч»)."""
    who = deed.who if met.me else met.who
    if deed.manner:
        return deed._replace(meet=who, said=met.said, each=True, since=since or 0.0, until=now + later_manner.COMPAT_WINDOW_S)
    lasts = KEPT_S if is_spoken(who) else WAIT_S
    return deed._replace(meet=who, said=met.said, since=since or 0.0, until=max(now, since or 0.0) + lasts, each=met.again,
                         gap=_gap(met, who, deed.who))


def _gap(met: Meeting, who: str, asker: str) -> int:
    if is_event(who) and not is_thing(who) and not (met.again and later_hear.is_sound(who)):  # собака лает с перерывами: каждый раз - не чаще
        return 0 if who == FREE or is_spoken(who) else CHANGE_S
    if who == ANYONE:
        return NOBODY_S
    if met.back or asker and is_him(who, (asker,)):
        return BACK_S
    return AGAIN_S if met.again else 0


def is_time(deed: Deed, seen: Seen, now: float) -> bool:
    """Тот ли это, кого ждали, и пришёл ли он: «когда я вернусь» - не раньше, чем уйдёт."""
    if not deed.meet or deed.done or now < deed.since or not _is_who(deed, seen):
        return False
    if deed.manner and deed.last:
        return seen.away >= later_manner.REARM_S and now - seen.here > deed.last and now - deed.last >= later_manner.REARM_S
    if deed.meet == LEFT:  # ``here`` - сколько никого нет; в чате просят, когда рядом уже пусто, - срок всё равно с просьбы
        return min(seen.here, now - deed.asked) >= LEFT_S and now - seen.here > deed.last
    return not deed.gap or seen.away >= deed.gap and now - seen.here >= (deed.last + SAME_S if deed.last else deed.asked)


def _is_who(deed: Deed, seen: Seen) -> bool:
    """«Кто-нибудь» - не тот, кто просил: он уже знает, что пришёл; и не кошка (``later_events``)."""
    if is_event(deed.meet) or is_event(seen.name):
        return deed.meet == seen.name
    names = (seen.name, *seen.aliases)
    return is_him(deed.meet, names) if deed.meet != ANYONE else not is_him(deed.who, names)


def changes(own: OwnState, deeds: Sequence[Deed]) -> List[Seen]:
    """Что переменилось у самого робота. «Когда освободишься» - сразу: свободен ли он, знает диалог, он и ждёт (``later_turns``)."""
    seen = [Seen(one.key, away=one.lasted, here=one.ago) for one in own.turned()]
    return [*seen, Seen(FREE)] if any(deed.meet == FREE and not deed.done for deed in deeds) else seen


def held(deed: Deed, now: float) -> Deed:
    """Ехать пора, а робот на проводе: тронется, как только его отключат."""
    return Deed(ACT, deed.text, deed.promise, chat=deed.chat, who=deed.who, asked=now, meet=UNPLUGGED, said="когда отключишь провод",
                until=now + HELD_S, gap=CHANGE_S)


def after(deed: Deed, seen: Seen, now: float) -> Deed:
    """Дело после встречи: сделано - или ждёт следующего раза."""
    met = seen.name or next(iter(seen.aliases), ANYONE)
    return deed._replace(last=now, met=met) if deed.each else deed._replace(done=now, met=met)


def asked_of(deeds: Sequence[Deed], seen: Seen, now: float) -> Optional[Deed]:
    """О каком деле ответ: последнее, что робот сделал при этом человеке, - и только что."""
    who = seen.name or ANYONE
    done = [deed for deed in deeds if deed.kind == ACT and not deed.manner and deed.met == who and now - (deed.done or deed.last) < ANSWER_S]
    return max(done, key=lambda deed: deed.done or deed.last, default=None)


def relay(deed: Deed, words: str, now: float) -> Deed:
    """Ответ - тому, кто просил спросить: «когда придёт Саша, передам: Степаныч отвечает: ключи у вахтёра»."""
    return Deed(REMIND, words, TELLS, asked=now, meet=deed.who, said=f"когда придёт {deed.who}", until=now + WAIT_S)


def asked_words(asked: datetime, now: datetime) -> str:
    """Когда просили: «в 15:20», а не сегодня - «27.12 в 15:20»."""
    return f"в {asked:%H:%M}" if asked.date() == now.date() else f"{asked:%d.%m} в {asked:%H:%M}"


__all__ = ["AGAIN_S", "ANSWER_S", "BACK_S", "HELD_S", "NOBODY_S", "Seen", "WAIT_S", "after", "asked_of", "asked_words", "changes", "held", "is_time",
           "relay", "seen_of", "waiting"]
