"""now_section.py — раздел ``now`` снимка хода: какой сейчас день и час (``clock_ask.moment_told``).

Без него модель берёт дату откуда придётся: 27.12.2026 на «какой сегодня праздник» она искала «3 ноября» — дату прошлой
выдачи поиска. Один на всех агентов робота: Личность, чат, ТАРС.
"""

from __future__ import annotations

import os
from datetime import datetime
from typing import Dict, Optional
from zoneinfo import ZoneInfo

from rob_box_dialog.clock_ask import moment_told

#: Пояс робота, как у тула часов: в его контейнере часы идут по Гринвичу.
TIMEZONE_ENV = "ROBOT_TIMEZONE"


def now_section(text: str = "") -> Dict[str, str]:
    """Раздел ``now``; ``text`` — реплика хода: назвали в ней «вчера» или «завтра» — и какое это число. Пояс не задан
    или такого нет — часы как есть: ход из-за этого не падает."""
    return {"now": moment_told(datetime.now(robot_zone()), text)}


def robot_zone() -> Optional[ZoneInfo]:
    """Пояс робота; не задан или такого нет — ``None``, часы как есть. По нему же дела на потом: «завтра в семь утра»."""
    return _zone(os.environ.get(TIMEZONE_ENV) or "")


def _zone(name: str) -> Optional[ZoneInfo]:
    try:
        return ZoneInfo(name) if name else None
    except (KeyError, ValueError, OSError):  # KeyError — ZoneInfoNotFoundError
        return None


__all__ = ["TIMEZONE_ENV", "now_section", "robot_zone"]
