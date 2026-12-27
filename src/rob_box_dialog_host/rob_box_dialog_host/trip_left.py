"""Сколько осталось ехать: остаток пути идущей поездки от тула навигации - ходу диалога (ADR-0165 §9.5).

Тему ведёт тул навигации робота, пока едет: ``std_msgs/String`` с JSON ``{"version": 1, "left_m": 12.3}`` раз в
секунду, а в конце поездки - ``null``. Число - ``distance_remaining`` навигации: путь до цели по плану, а не расстояние
по прямой. Хост держит последнее (:class:`TripLeft`) и отдаёт портом ``V2Ports.trip_left``: ход пишет его в раздел
``trip`` снимка («далеко ещё?»), вереница - в слова по дороге («Ещё метров 15 — и столовая.»).

Первое сообщение поездки - ``{"left_m": null, "started": true}``: навигация приняла цель, и до неё есть путь. Числа
ещё нет, но «Еду к точке холл.» говорить уже можно (:attr:`TripLeft.starts`, порт ``V2Ports.trip_starts``).

Ноль - не «приехал»: им навигация отвечает, пока плана нет, а у цели поездка кончается раньше нуля. Тема замолчала -
через :data:`FRESH_S` числа тоже нет. Чистый модуль: публикация, подписка и часы - у хоста.
"""

from __future__ import annotations

import json
import math
import time
from typing import Any, Callable, Optional

TOPIC = "/navigation/trip_left"
VERSION = 1
#: Старше этого число не о нынешней поездке: тул шлёт его раз в секунду.
FRESH_S = 3.0


def payload(left_m: Optional[float], started: bool = False) -> str:
    """Сообщение темы; ``None`` - поездка кончилась, а с ``started`` - только началась."""
    left = None if left_m is None else round(float(left_m), 2)
    return json.dumps({"version": VERSION, "left_m": left, **({"started": True} if started else {})})


def parse(text: Any) -> Optional[float]:
    """Остаток пути из сообщения темы, м; не разобрать, не число или не больше нуля - ``None``."""
    try:
        left = json.loads(text).get("left_m")
    except (AttributeError, TypeError, ValueError):
        return None
    number = isinstance(left, (int, float)) and not isinstance(left, bool)
    return float(left) if number and math.isfinite(left) and left > 0 else None


def begins(text: Any) -> bool:
    """Сообщение темы - начало поездки."""
    try:
        return json.loads(text).get("started") is True
    except (AttributeError, TypeError, ValueError):
        return False


class TripLeft:
    """Последний остаток пути и когда он пришёл (часы хоста ``clock``); сколько поездок началось - ``starts``."""

    def __init__(self, clock: Callable[[], float] = time.monotonic) -> None:
        self._clock = clock
        self._left: Optional[float] = None
        self._at = -math.inf
        self.starts = 0

    def feed(self, text: Any) -> None:
        """Сообщение темы (``msg.data``)."""
        self._left, self._at = parse(text), self._clock()
        self.starts += begins(text)

    def meters(self) -> Optional[float]:
        """Сколько метров осталось сейчас или ``None``: не едет или навигация молчит дольше :data:`FRESH_S`."""
        return self._left if self._clock() - self._at <= FRESH_S else None


__all__ = ["FRESH_S", "TOPIC", "TripLeft", "VERSION", "begins", "parse", "payload"]
