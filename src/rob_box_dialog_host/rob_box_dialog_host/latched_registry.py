"""Последнее сообщение защёлкнутой темы реестра для хода диалога: разбор и свежесть (rob_box_project#6159).

Темы реестров - точки активной карты ``/navigation/waypoints`` (#5694) и имена знакомых лиц ``/perception/people/names``
(#6188) - приходят ``std_msgs/String`` с JSON при изменении и не реже раза в 5 с, ``TRANSIENT_LOCAL``. Ход берёт из них
имена, по которым валидатор сверяет поездки и поиск человека до плана (``command._check_waypoints``,
``command._check_people``). Не знает (``None``): сообщений не было, тема молчит дольше :data:`STALE_S` (издатель
упал или перезапускается), разбор не дал имён - тогда ход не сверяет, ответит тул. Тема предметов карты
``/map_layer/items`` (#4369) приходит только при изменении: молчание у неё не поломка, срока у её реестра нет.
Чистый модуль: подписка и часы - у хоста.
"""

from __future__ import annotations

import time
from typing import Any, Callable, Optional, Tuple

#: Темы повторяют список не реже раза в 5 с; молчит дольше - реестр устарел.
STALE_S = 15.0

#: Разбор сообщения темы: имена или ``None`` - не знает.
Parse = Callable[[Any], Optional[Tuple[str, ...]]]


class LatchedRegistry:
    """Имена из последнего сообщения темы (разбор ``parse``) и когда оно пришло (часы хоста ``clock``).

    ``stale_s`` - сколько молчания темы делает реестр устаревшим; ``None`` - тема говорит только при изменении."""

    def __init__(self, parse: Parse, clock: Callable[[], float] = time.monotonic,
                 stale_s: Optional[float] = STALE_S) -> None:
        self._parse = parse
        self._clock = clock
        self._stale_s = stale_s
        self._names: Optional[Tuple[str, ...]] = None
        self._at: Optional[float] = None

    def feed(self, text: Any) -> None:
        """Сообщение темы (``msg.data``): неразобранное - реестр «не знаю», а не прежний список."""
        self._names = self._parse(text)
        self._at = self._clock()

    def names(self) -> Optional[Tuple[str, ...]]:
        """Имена из свежего сообщения или ``None`` - не знает."""
        if self._at is None or (self._stale_s is not None and self._clock() - self._at > self._stale_s):
            return None
        return self._names


__all__ = ["LatchedRegistry", "Parse", "STALE_S"]
