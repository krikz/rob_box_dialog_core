"""Дело на потом (``later``, ADR-0182): что это такое, часы робота и файл списка."""

from __future__ import annotations

import json
import os
import time
from datetime import datetime, tzinfo
from typing import Any, Callable, List, NamedTuple, Optional, Sequence

#: Виды дел (аргумент ``do`` тула): сказать человеку в срок, самому сделать в срок, сообщить, что время вышло.
REMIND, ACT, TIMER = "remind", "act", "timer"

Log = Callable[[str], None]


class Deed(NamedTuple):
    """Одно дело. ``due`` - секунда срока, если сказали «через»; ``at`` - местное время, если назвали час: сменился пояс, а
    семь утра осталось семью утра. ``days`` - дни недели повтора, ``every`` - повтор через столько секунд до ``until``,
    ``span`` - на сколько таймер. ``promise`` - то же от первого лица. ``chat`` - чат, откуда просили (пусто - голосом),
    ``who`` - кто, если его узнали, ``asked`` - когда."""

    kind: str
    text: str = ""
    promise: str = ""
    due: float = 0.0
    at: str = ""
    days: str = ""
    every: int = 0
    until: float = 0.0
    span: int = 0
    chat: str = ""
    who: str = ""
    asked: float = 0.0


class LocalClock:
    """Часы робота: секунды и местное время. ``zone`` - пояс: часы контейнера идут по Гринвичу; ``steady`` - без скачков."""

    def __init__(self, clock: Callable[[], float] = time.time, zone: Optional[tzinfo] = None,
                 steady: Callable[[], float] = time.monotonic) -> None:
        self._clock, self._zone, self._steady = clock, zone, steady
        self._gap = clock() - steady()

    def second(self) -> float:
        return self._clock()

    def local(self, second: float) -> datetime:
        """Местное время секунды, без пояса: так его и называют."""
        return datetime.fromtimestamp(second, self._zone).replace(tzinfo=None)

    def now(self) -> datetime:
        return self.local(self._clock()).replace(microsecond=0)

    def second_of(self, at: datetime) -> float:
        return (at.replace(tzinfo=self._zone) if self._zone else at).timestamp()

    def due(self, deed: Deed) -> float:
        """Секунда срока."""
        return self.second_of(datetime.fromisoformat(deed.at)) if deed.at else deed.due

    def jumped(self) -> float:
        """На сколько часы прыгнули с прошлого вопроса: робот узнал время из сети."""
        gap = self._clock() - self._steady()
        jump, self._gap = gap - self._gap, gap
        return jump


def listed(deeds: Sequence[Deed]) -> str:
    """Список одной строкой JSON: в файл и темой - диалогу (``rob_box_dialog_host.later_registry``)."""
    return json.dumps([deed._asdict() for deed in deeds], ensure_ascii=False)


def unlisted(line: Any) -> List[Deed]:
    """Список из :func:`listed`; не он - ``ValueError`` или ``TypeError``. Поле из версии новее, с которой робот откатился, - не
    повод забыть весь список."""
    return [Deed(**{name: row[name] for name in Deed._fields if name in row}) for row in json.loads(line)]


def read_deeds(path: str, log: Log) -> List[Deed]:
    """Список из файла; нет его или он битый - пусто."""
    try:
        with open(path, encoding="utf-8") as file:
            return unlisted(file.read())
    except FileNotFoundError:
        return []
    except (OSError, ValueError, TypeError) as problem:
        log(f"⚠️ [later] список дел не читается, начинаю с пустого: {problem}")
        return []


def write_deeds(path: str, deeds: Sequence[Deed], log: Log) -> None:
    """Список - в файл, разом: перезапуск посреди записи прежний не испортит. ``path`` пуст - без файла."""
    if not path:
        return
    fresh = f"{path}.tmp"
    try:
        os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
        with open(fresh, "w", encoding="utf-8") as file:
            file.write(listed(deeds))
        os.replace(fresh, path)
    except OSError as problem:
        log(f"⚠️ [later] список дел не записан ({problem}): держится до перезапуска")


__all__ = ["ACT", "Deed", "LocalClock", "Log", "REMIND", "TIMER", "listed", "read_deeds", "unlisted", "write_deeds"]
