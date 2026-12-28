"""Что запланировано на потом - для хода диалога (ADR-0182).

Владелец списка (у робота - тул ``later`` в ``mcp_server``) отдаёт его темой :data:`TOPIC`: ``std_msgs/String`` с
``rob_box_dialog.later_deed.listed``, ``TRANSIENT_LOCAL``, при каждом изменении. Ход берёт список портом ``V2Ports.planned``: он
есть в снимке, и отменить дело можно любыми словами. Молчание темы - не поломка: срока у реестра нет. Подписка - у хоста.
"""

from __future__ import annotations

import time
from datetime import tzinfo
from typing import Any, Callable, Optional, Tuple

from rob_box_dialog.later import Planned, planned
from rob_box_dialog.later_deed import Deed, LocalClock, unlisted
from rob_box_dialog.later_events import is_event, is_thing

from .latched_registry import LatchedRegistry

TOPIC = "/dialog/later/list"


def parse(text: Any) -> Optional[Tuple[Deed, ...]]:
    """Дела из сообщения темы; не разобралось или дел нет - ``None``."""
    try:
        return tuple(unlisted(text)) or None
    except (TypeError, ValueError):
        return None


class LaterRegistry(LatchedRegistry):
    """Последний список. ``zone`` - пояс робота: «завтра в семь утра» - по его часам."""

    def __init__(self, zone: Optional[tzinfo] = None, clock: Callable[[], float] = time.time) -> None:
        super().__init__(parse, clock, stale_s=None)
        self._time = LocalClock(clock, zone)

    def planned(self, chat: str = "") -> Tuple[Planned, ...]:
        """Дела глазами собеседника: ``chat`` - чат, пусто - голос."""
        return planned(self.names() or (), self._time, chat)

    def waiting(self) -> bool:
        """Ждёт ли хоть одно дело того, что видит диалог (``meet_watch.MeetWatch``): человека или кошку. О проводе и музыке знает сам
        список."""
        return any(deed.meet and not deed.done and (is_thing(deed.meet) or not is_event(deed.meet)) for deed in self.names() or ())


__all__ = ["LaterRegistry", "TOPIC", "parse"]
