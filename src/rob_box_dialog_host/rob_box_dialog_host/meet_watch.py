"""Кого робот видит и слышит - делам «когда придёт Маша…» (ADR-0182, ``rob_box_dialog.later_wait``).

Диалог знает, чьё лицо в кадре и чей голос узнан; список дел - у владельца тула. Пока в списке есть дело до встречи, :class:`MeetWatch`
раз в :data:`TELL_S` секунд говорит ему темой :data:`TOPIC`, кто рядом, сколько его не было до этого и сколько он уже здесь. Робот занят
(``ready``: говорит, поёт, распоряжается оператор) - молчит и скажет, когда освободится, если человек ещё рядом: дело, отданное занятому
роботу, пропало бы.

Одному кадру не верим: чужое лицо на миг похоже на знакомое, вешалка - на человека. Нужны :data:`FACE_FRAMES` кадра с лицом или
:data:`BODY_FRAMES` с человеком подряд; маркеру Встречи и узнанному голосу верим сразу. Так же - кошка, собака и мяч: «когда увидишь
кошку, пришли фото» (``rob_box_dialog.later_events``). Звуку - «когда залает собака, скажи» (``later_hear``) - тоже верим сразу: ухо уже
проверило его само. Стук короткий, а робот в эту секунду мог говорить: о звуке он скажет ещё :data:`HEARD_S` секунд. Поднятой руке
(``later_sign``) верим сразу: секунду её держали уже до этого. Опустил и поднял снова - новый знак.

«Когда все уйдут» - десять минут никого не видно и не слышно (``later_events.LEFT_S``), а камера при этом жива: шлёт кадры, в которых людей
нет. Чистый модуль: события и часы даёт хост.
"""

from __future__ import annotations

import math
import time
from dataclasses import dataclass
from typing import Callable, Dict, Optional, Sequence, Tuple

from rob_box_dialog.later_events import LEFT, LEFT_S, THINGS, is_event
from rob_box_dialog.later_hear import SOUNDS, is_sound
from rob_box_dialog.later_meet import ANYONE
from rob_box_dialog.later_sign import SIGNS, is_sign
from rob_box_dialog.later_wait import Seen
from rob_box_dialog.words import name_key

#: Контракт темы: ``std_msgs/String`` с :meth:`rob_box_dialog.later_wait.Seen.wire`.
TOPIC = "/dialog/met"
#: Кадров, чтобы поверить лицу и чтобы поверить, что это человек; подряд - не реже, чем раз в столько секунд.
FACE_FRAMES, BODY_FRAMES, FRAME_GAP_S = 2, 3, 3.0
#: Не видно и не слышно дольше - ушёл, следующий раз будет новой встречей; руку опустили - следующий знак будет новым, с.
GONE_S, LOWERED_S = 30.0, 2.0
#: Столько после последнего кадра или фразы человек ещё рядом, с; столько же после звука о нём ещё стоит сказать.
HERE_S, HEARD_S = 8.0, 60.0
#: Как часто повторять, пока он здесь: владелец мог перезапускаться, а робот - освободиться, с.
TELL_S = 4.0
#: Кто-то пришёл, а кто - видно не сразу: столько ждём, не узнаем ли, с.
WHO_S = 3.0
#: Уверенность детектора, ниже которой это ещё не человек.
BODY_SURE = 0.6
#: Пустого кадра не было дольше - камера молчит, и «никого» она не говорит; как часто повторять, что рядом никого, с.
EYES_S, LEFT_TELL_S = 30.0, 30.0
#: Ключ «кто угодно» среди встреч.
_SOMEBODY = ""


@dataclass
class _Visit:
    """Человек рядом - или кошка: с какой секунды и по какую, сколько не было до этого, как зовут, когда сказали."""

    since: float
    last: float
    away: float
    name: str = ""
    aliases: Tuple[str, ...] = ()
    told: float = -math.inf
    place: Optional[float] = None


def _gone(key: str) -> float:
    """Через сколько секунд тишины это уже новая встреча."""
    return LOWERED_S if is_sign(key) else GONE_S


def _lasts(key: str) -> float:
    """Сколько секунд после последнего раза это ещё «здесь»."""
    return HEARD_S if is_sound(key) else HERE_S


class MeetWatch:
    """``tell`` - сказать владельцу списка, ``waiting`` - ждёт ли встречи хоть одно дело, ``ready`` - свободен ли робот, ``called`` - имя и
    все клички человека (``people_registry.PeopleRegistry.called``)."""

    def __init__(self, tell: Callable[[Seen], None], waiting: Callable[[], bool], ready: Callable[[], bool] = lambda: True,
                 called: Callable[[str], Sequence[str]] = lambda name: (name,), clock: Callable[[], float] = time.monotonic) -> None:
        self.tell, self._waiting, self._ready, self._called, self._clock = tell, waiting, ready, called, clock
        self._start = clock()
        self._visits: Dict[str, _Visit] = {}
        self._hints: Dict[str, Tuple[float, float, int]] = {}  # кому ещё не верим: первый кадр, последний, сколько их
        self._anyone, self._empty, self._left_told = self._start, -math.inf, -math.inf  # кто-то рядом, пустой кадр, сказали «никого»

    def face(self, name: str = "", nickname: str = "", sure: bool = False) -> None:
        """Лицо в кадре; ``name`` пусто - имени не знаем, ``nickname`` - кличка такого лица; ``sure`` - маркер Встречи: он по многим
        кадрам."""
        if name or nickname:
            self._note(name_key(name or nickname), FACE_FRAMES if sure else 1, FACE_FRAMES, name, nickname)
        self._note(_SOMEBODY, BODY_FRAMES if sure else 1, BODY_FRAMES)
        self.tick()

    def body(self, confidence: float) -> None:
        """Человек в кадре, а лица не видно."""
        if confidence >= BODY_SURE:
            self._note(_SOMEBODY, 1, BODY_FRAMES)
            self.tick()

    def thing(self, seen: str, confidence: float) -> None:
        """Предмет или зверь в кадре: класс детектора («cat»)."""
        if seen in THINGS and confidence >= BODY_SURE:
            self._note(f"{ANYONE}{seen}", 1, BODY_FRAMES, f"{ANYONE}{seen}")
            self.tick()

    def sound(self, heard: str) -> None:
        """Звук, который узнало ухо: «bark». Незнакомое имя - не звук из списка."""
        if heard in SOUNDS:
            self._note(f"{ANYONE}{heard}", 1, 1, f"{ANYONE}{heard}")
            self.tick()

    def sign(self, shown: str, place: Optional[float] = None) -> None:
        """Знак рукой: «hand_up»; ``place`` - где этот человек в кадре (:class:`~rob_box_dialog.later_wait.Seen`)."""
        if shown in SIGNS:
            key = f"{ANYONE}{shown}"
            self._note(key, 1, 1, key)
            self._visits[key].place = place
            self.tick()

    def voice(self, name: str) -> None:
        """Узнан по голосу; ``name`` пусто - голос не узнан."""
        if name:
            self._note(name_key(name), FACE_FRAMES, FACE_FRAMES, name)
            self._note(_SOMEBODY, BODY_FRAMES, BODY_FRAMES)

    def heard(self) -> None:
        """Рядом говорят, роботу или нет: кто-то здесь, хоть его и не видно."""
        self._anyone = self._clock()

    def nobody(self) -> None:
        """Кадр, в котором людей нет: камера жива."""
        self._empty = self._clock()

    def tick(self) -> None:
        """Сказать, кто здесь. Хост зовёт и сам, раз в секунду: робот освободился, а нового кадра нет."""
        if not self._waiting():
            return
        now = self._clock()
        here = {key: visit for key, visit in self._visits.items() if now - visit.last <= _lasts(key)}
        known = any(key != _SOMEBODY and not is_event(key) for key in here)
        if known or now - here.get(_SOMEBODY, _Visit(now, now, 0.0)).since < WHO_S:
            here.pop(_SOMEBODY, None)  # кто это, уже знаем - или вот-вот узнаем
        due, alone = [visit for visit in here.values() if now - visit.told >= TELL_S], self._alone(now)
        if not (due or alone) or not self._ready():
            return
        for visit in due:
            visit.told = now
            self.tell(Seen(visit.name, visit.aliases, round(visit.away, 1), round(now - visit.since, 1), place=visit.place))
        if alone:
            self._left_told = now
            self.tell(Seen(LEFT, here=alone))

    def alone(self) -> float:
        """Сколько секунд рядом никого не видно и не слышно; камера молчит - 0: тогда робот этого не знает."""
        now = self._clock()
        return round(now - self._anyone, 1) if now - self._empty <= EYES_S else 0.0

    def _alone(self, now: float) -> float:
        """Сколько секунд рядом никого - пора сказать. Кто-то есть, камера молчит или об этом только что сказано - 0."""
        quiet = self.alone()
        return quiet if quiet >= LEFT_S and now - self._left_told >= LEFT_TELL_S else 0.0

    def _note(self, key: str, frames: int, enough: int, name: str = "", nickname: str = "") -> None:
        """Кадр или фраза: человек всё ещё здесь - или пришёл, если кадров хватает."""
        now = self._clock()
        visit = self._visits.get(key)
        if visit is not None and now - visit.last <= _gone(key):
            visit.last = now
            self._anyone = self._anyone if is_event(key) else now
            return
        first, last, count = self._hints.pop(key, (now, now, 0))
        if now - last > FRAME_GAP_S:
            first, count = now, 0
        if count + frames < enough:
            self._hints[key] = (first, now, count + frames)
            return
        known = tuple(self._called(name)) if name and not is_event(name) else ()
        aliases = tuple(one for one in (*known, nickname) if one and one != name)
        self._visits[key] = _Visit(first, now, first - (visit.last if visit else self._start), name, aliases)
        self._anyone = self._anyone if is_event(key) else now


__all__ = ["BODY_FRAMES", "BODY_SURE", "EYES_S", "FACE_FRAMES", "GONE_S", "HEARD_S", "HERE_S", "LEFT_TELL_S", "LOWERED_S", "MeetWatch", "TELL_S",
           "TOPIC", "WHO_S"]
