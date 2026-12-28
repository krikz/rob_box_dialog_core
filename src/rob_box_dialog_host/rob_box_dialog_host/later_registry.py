"""Что запланировано на потом - для хода диалога (ADR-0182).

Владелец списка (у робота - тул ``later`` в ``mcp_server``) отдаёт его темой :data:`TOPIC`: ``std_msgs/String`` с
``rob_box_dialog.later_deed.listed``, ``TRANSIENT_LOCAL``, при каждом изменении. Ход берёт список портом ``V2Ports.planned``: он
есть в снимке, и отменить дело можно любыми словами. Молчание темы - не поломка: срока у реестра нет. Подписка - у хоста.
"""

from __future__ import annotations

import time
from datetime import tzinfo
from typing import Any, Callable, Optional, Tuple, Union

from rob_box_dialog import later_spoken
from rob_box_dialog.address import ALONE_PHRASE, ASK_REPLY, GREETING_REPLY, HELD, SOURCE_TELEGRAM, VOICE, Addressed, Decision
from rob_box_dialog.backlog import Heard
from rob_box_dialog.later import Planned, for_chat, planned, word_turn
from rob_box_dialog.later_deed import Deed, LocalClock, unlisted
from rob_box_dialog.later_events import of_dialogue
from rob_box_dialog.later_wait import Seen
from rob_box_dialog.later_words import is_trip

from .latched_registry import LatchedRegistry

TOPIC = "/dialog/later/list"
#: Чем бывает условное слово: фразой роботу, в чат - и фразой в окне его ответа. «Поехали» на «Поехали?» - согласие, а не слово.
_NAMED, _UNNAMED = (VOICE, SOURCE_TELEGRAM), (ALONE_PHRASE, ASK_REPLY, GREETING_REPLY)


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
        """Ждёт ли хоть одно дело того, что видит диалог (``meet_watch.MeetWatch``): человека, кошку, пустую комнату. О проводе и музыке
        знает сам список."""
        return any(deed.meet and not deed.done and of_dialogue(deed.meet) for deed in self.names() or ())

    def called(self, decision: Decision, heard: Optional[Heard] = None, chat: str = "", listens: bool = True) -> Union[Decision, Seen]:
        """«Когда я скажу „вечеринка“, включи музыку»: вся фраза - условное слово, и ход получает саму просьбу; другие слова - ``decision``
        как есть. Ответа ждут в другом чате - весть владельцу списка (``meet_watch.TOPIC``). Слово слышно и без имени робота, пока он
        слушает (``LaterTurns.listens``), но с места он тогда не тронется: «поехали!» говорят и друг другу."""
        said = _phrase(decision, heard if listens else None)
        deed = self._deed(said.text, isinstance(decision, Addressed) and decision.source in _NAMED) if said else None
        if said is None or deed is None:
            return decision
        return Seen(deed.meet) if for_chat(deed) and deed.chat != chat else word_turn(deed, said, self._time)

    def _deed(self, phrase: str, named: bool) -> Optional[Deed]:
        """Дело, чьё условное слово - вся фраза."""
        words = (deed for deed in self.names() or () if not deed.done and later_spoken.called(deed.meet, phrase))
        return next((deed for deed in words if named or not is_trip(deed)), None)


def _phrase(decision: Decision, heard: Optional[Heard]) -> Optional[Addressed]:
    """Фраза, которая может быть условным словом: роботу, в окне его ответа или мимо него; личность у оператора - не слушаем."""
    if isinstance(decision, Addressed):
        return decision if decision.source in (*_NAMED, *_UNNAMED) else None
    return None if heard is None or decision.reason == HELD else Addressed(heard.text, VOICE, utterance_id=heard.utterance_id)


__all__ = ["LaterRegistry", "TOPIC", "parse"]
