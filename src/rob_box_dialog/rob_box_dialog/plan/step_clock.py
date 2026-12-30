"""Стенные часы, которые замечают свой прыжок.

У плат робота и у колонки нет батарейки часов: после включения идёт время прошлого выключения, а когда появляется сеть, chrony
переставляет часы разом - на минуты (Sound Pi, 10.12.2026) или на сутки (колонка в дороге, 30.12.2026: на 83 тыс. секунд посреди
сказки). Отметки, взятые до прыжка, после него «сутки назад», и сторож снимает то, что звучит. Монотонные часы хосту выступления
не годятся: такт подложки приходит от плеера в стенном времени.

:class:`StepClock` сверяет стенные часы с монотонными на каждом вопросе и о прыжке говорит, а отметки выступления едут вместе
с часами (:func:`shift`).
"""

from __future__ import annotations

import time
from typing import TYPE_CHECKING, Callable, Optional, Tuple

from rob_box_dialog import knowledge as kn

if TYPE_CHECKING:  # pragma: no cover - только для подсказок типов
    from rob_box_dialog.plan.perform import PerformBlock


class StepClock:
    """Время стены (``wall``); прыгнуло с прошлого вопроса больше ``knowledge.CLOCK_STEP_S`` - ``on_step(секунд)`` до ответа.
    ``steady`` - часы, что не прыгают; не даны - ``time.monotonic``, а для чужих ``wall`` (тест) - они же: прыжка нет."""

    def __init__(self, on_step: Callable[[float], None], wall: Callable[[], float] = time.time,
                 steady: Optional[Callable[[], float]] = None) -> None:
        self._on_step, self._wall = on_step, wall
        self._steady = steady or (time.monotonic if wall is time.time else wall)
        self._last: Optional[Tuple[float, float]] = None

    def __call__(self) -> float:
        wall, steady = self._wall(), self._steady()
        was_wall, was_steady = self._last or (wall, steady)
        self._last = (wall, steady)
        step = (wall - was_wall) - (steady - was_steady)
        if abs(step) > kn.CLOCK_STEP_S:
            self._on_step(step)
        return wall


def shift(block: "PerformBlock", step_s: float) -> None:
    """Часы хоста переставили на ``step_s`` секунд: отметки выступления едут вместе с ними. Звук прыжка не слышит - конец
    реплики и такт подложки остаются теми же моментами. Без этого сторож видел «нет событий 83429 с» и снимал сказку посреди
    слова. Функция модуля, не метод: класс выступления на пороге бюджета (ADR-0145)."""
    block._last_event += step_s
    block.began_at += step_s
    block._spoke_at += step_s
    for part in (block.lines, block.speech, block.backing):
        part.shift(step_s)
    block.log(f"часы переставили на {step_s:+.0f} с — выступление идёт дальше")


__all__ = ["StepClock", "shift"]
