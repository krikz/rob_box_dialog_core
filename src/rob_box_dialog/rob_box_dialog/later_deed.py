"""Дело на потом (``later``, ADR-0182): что это такое, часы робота и где лежит список."""

from __future__ import annotations

import json
import os
import time
from datetime import datetime, tzinfo
from typing import Any, Callable, List, NamedTuple, Optional, Sequence

#: Виды дел (аргумент ``do`` тула): сказать человеку в срок, самому сделать в срок, сообщить, что время вышло.
REMIND, ACT, TIMER = "remind", "act", "timer"
#: Сколько помнить сделанное при встрече, с.
KEPT_S = 86400.0

Log = Callable[[str], None]


class Deed(NamedTuple):
    """Одно дело. ``due`` - секунда срока, если сказали «через»; ``at`` - местное время, если назвали час: сменился пояс, а
    семь утра осталось семью утра. ``days`` - дни недели повтора, ``every`` - повтор через столько секунд до ``until``,
    ``span`` - на сколько таймер. ``promise`` - то же от первого лица. ``chat`` - чат, откуда просили (пусто - голосом),
    ``who`` - кто, если его узнали, ``asked`` - когда.

    Дело до встречи (``later_wait``): ``meet`` - с кем (имя или ``later_meet.ANYONE``), ``said`` - условие словами робота, ``since`` - не
    раньше этой секунды, ``until`` - сколько ждать, ``gap`` - сколько секунд его перед этим не было видно, ``each`` - каждый раз
    (``last`` - прошлый), ``mine`` - сказать не встреченному, а тому, кто просил. ``done`` - когда сделано, ``met`` - при ком и ``answer`` -
    что он ответил: сделанное робот помнит ещё :data:`KEPT_S` - «ты передал?»."""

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
    meet: str = ""
    said: str = ""
    since: float = 0.0
    gap: int = 0
    each: bool = False
    mine: bool = False
    last: float = 0.0
    done: float = 0.0
    met: str = ""
    answer: str = ""
    manner: str = ""  # только ключ из later_manner.GREETINGS, не текст поручения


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
        """Секунда срока; у дела до встречи - до какой ждать, у сделанного - до какой помнить."""
        if deed.done or deed.meet:
            return deed.done + KEPT_S if deed.done else deed.until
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


class Shelf:
    """Где лежат дела: в файле ``path`` и у диалога (``tell``). Дела проверок на роботе (e2e, стенд) - отдельно от боевых
    (:meth:`trial`)."""

    def __init__(self, path: str, log: Log, tell: Callable[[str], None]) -> None:
        self._path, self._log, self._tell = path, log, tell
        self.items: List[Deed] = read_deeds(path, log) if path else []
        self._aside: Optional[List[Deed]] = None  # боевые, пока идут проверки
        tell(listed(self.items))

    def keep(self, items: Sequence[Deed]) -> None:
        self.items = list(items)
        write_deeds(self._path, self._lasting(), self._log)
        self._tell(listed(self.items))

    def trial(self, on: bool) -> None:
        """Проверки начались или кончились. Их дела кончаются вместе с ними: «через пять минут поезжай в столовую» со стенда робот
        исполнил бы уже в бою. Боевые ждут, а напоминания в чат - общие: они никуда не едут и не звучат."""
        if on == (self._aside is not None):
            return
        lasting = self._lasting()
        self._aside = [deed for deed in lasting if not _to_chat(deed)] if on else None
        self.keep([deed for deed in lasting if _to_chat(deed)] if on else lasting)
        self._log(f"⏰ [later] проверки {'начались' if on else 'кончились'}, боевых дел {len(lasting)}")

    def shift(self, jump: float) -> None:
        """Часы прыгнули на ``jump`` - «через пять минут» остаётся через пять минут."""
        if not any(deed.due or deed.meet for deed in (*self.items, *(self._aside or ()))):
            return
        self._log(f"⏰ [later] часы прыгнули на {jump:.0f} с")
        if self._aside is not None:
            self._aside = [_shifted(deed, jump) for deed in self._aside]
        self.keep([_shifted(deed, jump) for deed in self.items])

    def _lasting(self) -> List[Deed]:
        """Дела, что переживут проверки и перезапуск."""
        return self.items if self._aside is None else [*self._aside, *(deed for deed in self.items if _to_chat(deed))]


def _to_chat(deed: Deed) -> bool:
    """Напоминание в чат: робот при нём не едет и не говорит. Просьба из чата передать что-то встреченному звучит вслух."""
    return bool(deed.chat) and deed.kind != ACT and not (deed.meet and deed.text and not deed.mine)


#: Секунды дела, отсчитанные по часам робота.
_COUNTED = ("due", "until", "asked", "last", "done")


def _shifted(deed: Deed, jump: float) -> Deed:
    """Срок «через» и ожидание встречи прыгают вместе с часами, названный час остаётся."""
    if not deed.due and not deed.meet:
        return deed
    return deed._replace(**{name: getattr(deed, name) + jump for name in _COUNTED if getattr(deed, name)})


__all__ = ["ACT", "Deed", "KEPT_S", "LocalClock", "Log", "REMIND", "Shelf", "TIMER", "listed", "read_deeds", "unlisted", "write_deeds"]
