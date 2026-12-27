"""Реестр точек активной карты для хода диалога (rob_box_project#6159; договорённость с vector 18.12.2026 01:13Z).

Последнее сообщение темы ``/navigation/waypoints`` (контракт rob_box_project#5694: ``std_msgs/String`` с JSON
``{version, map, frame_id, stamp, waypoints: [{name, x, y, yaw}]}``, при изменении и не реже раза в 5 с,
``TRANSIENT_LOCAL``) - имена, по которым едет ``navigate_to_waypoint``. Ход берёт их портом ``V2Ports.waypoints``, и
валидатор не пускает поездку к точке, которой нет (``command._check_waypoints``: стенд HIL 18.12.2026 00:22Z, «кабинет
начальника»). Не знает (:meth:`WaypointRegistry.names` - ``None``): сообщений не было или тема молчит дольше
:data:`STALE_S`, активной карты нет (пустое имя карты или пустой список), сообщение не разобрано - тогда ход точки не
сверяет, ответит тул. Чистый модуль: подписка и часы - у хоста (``dialog_node``).
"""

from __future__ import annotations

import json
import time
from typing import Any, Callable, Mapping, Optional, Tuple

from .latched_registry import STALE_S, LatchedRegistry

#: Тема реестра точек (публикует ``mcp_server``, rob_box_project#5694).
TOPIC = "/navigation/waypoints"


def parse(text: Any) -> Optional[Tuple[str, ...]]:
    """Имена точек из сообщения темы или ``None``: не JSON-объект, карты нет, список пуст."""
    data = _read(text)
    points = data.get("waypoints") if _map(data) else None
    names = tuple(_name(point) for point in points) if isinstance(points, list) else ()
    return tuple(name for name in names if name) or None


def map_of(text: Any) -> str:
    """Имя активной карты из сообщения темы; карты нет или сообщение не разобрано - ``""``."""
    return _map(_read(text))


def _read(text: Any) -> Mapping[str, Any]:
    try:
        data = json.loads(text)
    except (TypeError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _map(data: Mapping[str, Any]) -> str:
    return str(data.get("map") or "").strip()


def _name(point: Any) -> str:
    return str(point.get("name") or "").strip() if isinstance(point, dict) else ""


class WaypointRegistry(LatchedRegistry):
    """Имена точек из последнего сообщения темы и когда оно пришло (часы хоста ``clock``); без карты - «не знаю»."""

    def __init__(self, clock: Callable[[], float] = time.monotonic) -> None:
        super().__init__(parse, clock)
        self._map = ""

    def feed(self, text: Any) -> None:
        super().feed(text)
        self._map = map_of(text) or self._map

    def map_name(self) -> str:
        """Имя активной карты из последнего сообщения, где оно было: по нему координаты прошлой карты узнаются чужими
        (``way_back``). Тема молчит - карта прежняя."""
        return self._map


__all__ = ["STALE_S", "TOPIC", "WaypointRegistry", "map_of", "parse"]
