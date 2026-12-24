"""Клички предметов карты для хода диалога (rob_box_project#4369).

Последнее сообщение темы ``/map_layer/items`` (``std_msgs/String`` с JSON ``{"v": 1, "map": …, "items": [{"class_name":
"couch", "state": "confirmed", "portrait": {"nickname": "Барсик", "former": ["Рыжик"]}}]}``, ``TRANSIENT_LOCAL``;
издатель - слой карты робота, ``rob_box_perception.map_layer``) - нынешние и прежние клички предметов. Ход берёт их
портом ``V2Ports.map_items``: «как там Барсик?» и «поезжай к Барсику» открывают тулы предметов
(``tools_view.map_item_tools``), хотя слова «диван» в просьбе нет. Кличка пропавшего предмета тоже здесь: что он
пропал, скажет тул.

Тема приходит только при изменении, поэтому срока у реестра нет. Не знает (``None``): сообщений не было, кличек нет
или сообщение не разобрано - тогда предмет открывает только слово класса. Чистый модуль: подписка - у хоста
(``dialog_node``).
"""

from __future__ import annotations

import json
import time
from typing import Any, Callable, Dict, Optional, Tuple

from .latched_registry import LatchedRegistry

#: Тема предметов карты (публикует ``map_layer``, rob_box_project#4369).
TOPIC = "/map_layer/items"


def parse(text: Any) -> Optional[Tuple[str, ...]]:
    """Клички из сообщения темы, без повторов, в порядке темы, или ``None``: не JSON-объект, кличек нет."""
    try:
        data = json.loads(text)
    except (TypeError, ValueError):
        return None
    items = data.get("items") if isinstance(data, dict) else None
    known: Dict[str, None] = {}
    for item in items if isinstance(items, list) else ():
        for nickname in _nicknames(item):
            known.setdefault(nickname, None)
    return tuple(known) or None


def _nicknames(item: Any) -> Tuple[str, ...]:
    """Нынешняя кличка предмета и прежние (пустые - мимо)."""
    portrait = item.get("portrait") if isinstance(item, dict) else None
    if not isinstance(portrait, dict):
        return ()
    former = portrait.get("former")
    words = (portrait.get("nickname"), *(former if isinstance(former, list) else ()))
    return tuple(str(word).strip() for word in words if str(word or "").strip())


class MapItemRegistry(LatchedRegistry):
    """Клички предметов карты из последнего сообщения темы - без срока: тема говорит только при изменении."""

    def __init__(self, clock: Callable[[], float] = time.monotonic) -> None:
        super().__init__(parse, clock, stale_s=None)


__all__ = ["MapItemRegistry", "TOPIC", "parse"]
