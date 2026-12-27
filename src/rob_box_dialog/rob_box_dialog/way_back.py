"""Вернуться туда, откуда послали: «съезди в холл и вернись сюда», «доложи мне», «вернись обратно» (ADR-0165 §9.7).

Точки «здесь» на карте нет, и куда возвращаться, модель выбирала наугад: на «съезди в холл и вернись сюда» 11 ответов из 12
кончались в столовой, на кухне или в аудитории, на «вернись обратно» девять - в холле (живая модель, сухой стенд
27.12.2026). Теперь у хода есть ещё одно место - ``knowledge.BACK_PLACE``, «точка старта». Для плана, слов по дороге и вопроса
«Поехать: …?» это имя точки, как остальные; едет к нему робот по координатам, которые код запомнил на отъезде
(``ToolCall.spot``). Модели о нём говорят, когда просят вернуться, привезти, доложить или провести гостей (:func:`asked_back`).

Где эта точка, решает порядок поездок (:func:`with_spots`): после других мест - где робот стоял, когда его послали; первой в
команде - откуда он приехал сюда. Новое место запоминается, когда стоящего робота посылает человек (``turn.leaving``): в пути, на
продолжении просьбы и когда маршрут уже вёл обратно, оно прежнее.

Одно на робота: голос и чаты делят :class:`WayBack`, поэтому «вернись обратно» из чата знает поездку, о которой просили
голосом. Чистый модуль: позу и имя карты даёт хост.
"""

from __future__ import annotations

from dataclasses import replace
from types import MappingProxyType
from typing import Callable, List, Optional, Sequence, Tuple

from rob_box_dialog import knowledge as kn
from rob_box_dialog.command import ToolCall
from rob_box_dialog.waypoint_names import resolve
from rob_box_dialog.words import has_form, has_word

#: Место на карте: ``x``, ``y`` в метрах и курс в радианах.
Spot = Tuple[float, float, float]


class WayBack:
    """Откуда робот уехал в последний раз. ``pose`` - где он сейчас (``None`` - не знает), ``map_name`` - карта, на которой
    это место: сменили карту - прежние координаты ничего не значат; ``moving`` - едет ли он сейчас, кто бы ни послал (чат
    поездок голоса не видит): место посреди дороги - не то, куда просят вернуться."""

    def __init__(self, pose: Callable[[], Optional[Spot]], map_name: Callable[[], str] = lambda: "",
                 moving: Callable[[], bool] = lambda: False) -> None:
        self._pose, self._map_name, self._moving = pose, map_name, moving
        self._start: Optional[Spot] = None
        self._map = ""
        self._left = False

    def known(self) -> bool:
        """Есть ли о чём говорить: робот знает, где стоит, или помнит, откуда уехал."""
        return self._pose() is not None or self._held() is not None

    def leave(self, fresh: bool) -> Tuple[Optional[Spot], Optional[Spot]]:
        """Робот отправляется: ``(откуда он приехал сюда, откуда выезжает)``. ``fresh`` - выезжает с нового места. Ещё никуда не
        ездил - приехал сюда же: на «вернись обратно» он ответит «Я уже на точке старта.»"""
        here = self._pose()
        came_from = self._held() if self._left else here
        if not self._left or (fresh and not self._moving()):
            self._start, self._map = here, self._map_name()
        self._left = True
        return came_from, self._held()

    def _held(self) -> Optional[Spot]:
        return self._start if self._map == self._map_name() else None


def asked_back(text: str) -> bool:
    """Просят ли вернуться, привезти, доложить (``knowledge.BACK_STEMS``, ``BACK_FORMS``) или провести гостей: тогда модели
    говорят об этом месте."""
    return has_word(text, (*kn.BACK_STEMS, *kn.TOUR_STEMS)) or has_form(text, kn.BACK_FORMS)


def is_back(call: ToolCall) -> bool:
    """Поездка к «точке старта», в любом падеже."""
    return call.tool == kn.TRIP_OFFER_TOOL and resolve(str(call.args.get(kn.WAYPOINT_ARG) or ""), (kn.BACK_PLACE,)).name is not None


def leaves(call: ToolCall) -> bool:
    """Уедет ли робот этим действием с места: поездка или подъезд к человеку по имени. Разворот к гостям и подъезд к тому, кто
    рядом, - нет: «проведи гостей обратно» начинается с них, а ведёт туда, откуда приехали."""
    return call.tool in kn.LATE_SPOKEN_TOOLS or (call.tool == kn.APPROACH_TOOL and bool(call.args.get(kn.APPROACH_NAME_FIELD)))


def with_spots(actions: Sequence[ToolCall], came_from: Optional[Spot], start: Optional[Spot]) -> Tuple[ToolCall, ...]:
    """Действия, где у поездок к «точке старта» стоят координаты: первой в команде - ``came_from``, после других мест - ``start``.
    Места не знаем - поездка уходит по имени, и тул честно ответит «Не знаю точку старта.»"""
    out: List[ToolCall] = []
    gone = False
    for call in actions:
        if is_back(call):
            call = replace(call, args=MappingProxyType({kn.WAYPOINT_ARG: kn.BACK_PLACE}), spot=start if gone else came_from)
        gone = gone or leaves(call)
        out.append(call)
    return tuple(out)


__all__ = ["Spot", "WayBack", "asked_back", "is_back", "leaves", "with_spots"]
