"""Где робот на карте: последняя поза локализации - ходу диалога (ADR-0165 §9.7, ``rob_box_dialog.way_back``).

По ней робот возвращается туда, откуда его послали: «съезди в холл и вернись сюда». Тему ``/rtabmap/localization_pose``
(``geometry_msgs/PoseWithCovarianceStamped``, кадр ``map``, около раза в секунду) читает хост и отдаёт числа в :meth:`RobotPose.feed`.
Места не знаем (:meth:`RobotPose.spot` - ``None``): сообщений не было, тема молчит дольше :data:`FRESH_S` или локализации ещё
нет - rtabmap ставит тогда дисперсию :data:`NOT_LOCALIZED`. Чистый модуль: подписка и часы - у хоста.
"""

from __future__ import annotations

import math
import time
from typing import Callable, Optional

from rob_box_dialog.way_back import Spot

#: Старше этого поза не о том, где робот сейчас.
FRESH_S = 5.0
#: Дисперсия ``x`` у «ещё не локализован» (rtabmap: 9999 на диагонали); больше бывает у направления, которого не видно.
NOT_LOCALIZED = 9999.0


class RobotPose:
    """Последняя поза и когда она пришла (часы хоста ``clock``)."""

    def __init__(self, clock: Callable[[], float] = time.monotonic) -> None:
        self._clock = clock
        self._spot: Optional[Spot] = None
        self._at = -math.inf

    def feed(self, x: float, y: float, theta: float, variance: float = 0.0) -> None:
        """Поза из темы: метры, радианы и дисперсия ``x``."""
        good = all(map(math.isfinite, (x, y, theta))) and variance < NOT_LOCALIZED
        self._spot = (float(x), float(y), float(theta)) if good else None
        self._at = self._clock()

    def spot(self) -> Optional[Spot]:
        """Где робот сейчас или ``None`` - не знает."""
        return self._spot if self._clock() - self._at <= FRESH_S else None


def yaw(x: float, y: float, z: float, w: float) -> float:
    """Курс из кватерниона, радианы."""
    return math.atan2(2.0 * (w * z + x * y), 1.0 - 2.0 * (y * y + z * z))


__all__ = ["FRESH_S", "NOT_LOCALIZED", "RobotPose", "yaw"]
