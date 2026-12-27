"""Дела на потом, чей срок подошёл, - ходами диалога (ADR-0182, ``rob_box_dialog.later``).

Владелец списка (у робота - тул ``later`` в ``mcp_server``) шлёт дело темой :data:`TOPIC`; хост отдаёт его
:meth:`LaterTurns.work`. Дело из чата идёт ходом того же чата, остальные - ходом Личности:

* напоминание и таймер звучат, как только робот договорил, не позже :data:`SAY_WAIT_S`; никто не отозвался - ещё раз через
  :data:`AGAIN_S`: с первого раза можно и не услышать;
* отложенная просьба ждёт свободного робота: маршрут, песню и разговор не рвёт. Не дождалась за :data:`ACT_WAIT_S` - робот
  говорит, что не сделал; повторяющуюся молча пропускает до следующего раза.

Чистый модуль: тему и цикл даёт хост.
"""

from __future__ import annotations

import math
import time
from typing import Any, Awaitable, Callable, Sequence, Set, Tuple

from rob_box_dialog import knowledge as kn
from rob_box_dialog import later_plans, phrases
from rob_box_dialog.address import Addressed
from rob_box_dialog.chats import chat_of
from rob_box_dialog.later import ACT, Due, due_turn
from rob_box_dialog.turn import robot_sounds, routes, trips_in_flight
from rob_box_dialog.words import has_word, name_tokens

#: Контракт темы: ``std_msgs/String`` с :meth:`rob_box_dialog.later.Due.wire`.
TOPIC = "/dialog/later"
#: Сколько ждать свободного робота, с: напоминанию - пока договорит, просьбе - пока доедет.
SAY_WAIT_S, ACT_WAIT_S = 60.0, 900.0
#: Напоминание никто не услышал - повторить через столько, с.
AGAIN_S = 30.0
#: Человек только что говорил с роботом - идёт разговор, с.
TALK_S = 6.0
POLL_S = 1.0
#: Кадры сессии, при которых сам робот ничего не начинает: руль у оператора, рот заклеен.
_HANDS_OFF = ("OperatorHold", "Silence")
#: ...и при которых он ждёт ответа на свой вопрос: своя реплика закрыла бы человеку окно.
_ASKING = (kn.ASK_REPLY_SCENE, kn.TOOL_ASK_SCENE, kn.TRIP_ASK_SCENE, kn.STOP_TALK_SCENE, "GreetingReply", "PerformAsk", "Identity")
#: Чем отвечают на напоминание, не обращаясь к роботу по имени, - коротко, не длиннее стольких слов.
_GOT_IT: Tuple[str, ...] = ("спасиб", "поня", "хорошо", "ладно", "окей", "ага", "угу", "слыш", "иду", "бегу", "помню", "уже", "принят")
_GOT_IT_WORDS = 4


async def _sleep(seconds: float) -> None:
    import asyncio  # noqa: PLC0415 - asyncio тянет socket: импорт пакета чистый (test_purity)

    await asyncio.sleep(seconds)


class LaterTurns:
    """``engine`` - движок Личности, ``run`` - её ход (с замком ходов хоста), ``chats`` - ходы чатов (``chats.ChatTurns``),
    ``moving`` - едет ли робот, кто бы его ни послал."""

    def __init__(self, engine: Callable[[], Any], run: Callable[[Addressed], Awaitable[Any]], chats: Any,
                 log: Callable[[str], None] = lambda line: None, clock: Callable[[], float] = time.monotonic,
                 sleep: Callable[[float], Awaitable[None]] = _sleep, moving: Callable[[], bool] = lambda: False) -> None:
        self._engine, self._run, self._chats, self._log, self._clock, self._sleep = engine, run, chats, log, clock, sleep
        self._moving = moving
        self._heard_at = -math.inf
        self._waiting: Set[str] = set()
        self._order: Any = None  # просьбы - по одной: вторая ждёт, пока робот доедет по первой
        self._era = 0  # начались или кончились проверки (:meth:`forget`)

    def heard(self) -> None:
        """Человек обратился к роботу: напоминание услышано, а своё робот пока не начинает."""
        self._heard_at = self._clock()

    def overheard(self, text: str) -> None:
        """Фраза не роботу: «спасибо», «понял, иду» - напоминание услышано."""
        if len(name_tokens(text)) <= _GOT_IT_WORDS and has_word(text, _GOT_IT):
            self.heard()

    def forget(self) -> None:
        """Начались или кончились проверки (e2e, стенд): что ещё ждёт свободного робота, просили в другом режиме - не делаем."""
        self._era += 1

    def work(self, due: Due) -> Awaitable[None]:
        """Дело, чей срок подошёл (``later.heard`` из темы), - работа для цикла ходов."""
        return self._say(due) if due.say else self._act(due)

    async def _say(self, due: Due) -> None:
        era = self._era
        if due.chat:
            await self._turn(due, era)
            return
        await self._free(self._clock() + SAY_WAIT_S, self._talking, era)
        said_at = self._clock()
        await self._turn(due, era)
        if due.kind == ACT:  # почему не поехал - говорит один раз: сделать тут нечего
            return
        await self._sleep(AGAIN_S)
        if self._heard_at < said_at:
            await self._turn(due, era)

    async def _act(self, due: Due) -> None:
        same, era = f"{due.chat} {due.text}", self._era
        if same in self._waiting:
            self._log("⏰ [later] прошлый раз ещё ждёт - этот пропускаю")
            return
        import asyncio  # noqa: PLC0415

        self._order, until = self._order or asyncio.Lock(), self._clock() + ACT_WAIT_S
        self._waiting.add(same)
        try:
            async with self._order:
                await self._turn(due, era) if await self._free(until, self._busy, era) else await self._give_up(due)
        finally:
            self._waiting.discard(same)

    async def _give_up(self, due: Due) -> None:
        """Робот так и не освободился. Обещал - значит, скажет, что не сделал; повторяющееся сделает в следующий раз."""
        self._log(f"⏰ [later] робот занят дольше {ACT_WAIT_S:.0f} с - просьбу пропускаю")
        engine = self._engine()
        again = any(plan.again and plan.text == due.text for plan in later_plans.known(engine._ports))
        if not again and engine.session.snapshot.top("Silence") is None:
            await self._turn(due._replace(say=phrases.text("later.busy", what=due.text)), self._era)

    async def _turn(self, due: Due, era: int) -> None:
        if era != self._era:
            self._log(f"⏰ [later] просили в другом режиме - не делаю: {due.kind}")
            return
        addressed = due_turn(due)
        chat = chat_of(due.chat) if due.chat else None
        await (self._run(addressed) if chat is None else self._chats.run(chat, addressed))

    async def _free(self, until: float, busy: Callable[[], bool], era: int) -> bool:
        """Дождаться, пока робот освободится; ``False`` - не дождались. Сменился режим - ждать нечего."""
        while busy() and era == self._era:
            if self._clock() >= until:
                return False
            await self._sleep(POLL_S)
        return True

    def _frame(self, kinds: Sequence[str]) -> bool:
        snapshot = self._engine().session.snapshot
        return any(snapshot.top(kind) is not None for kind in kinds)

    def _talking(self) -> bool:
        """Звучит ли робот, говорят ли с ним, ждёт ли он ответа."""
        engine = self._engine()
        spoke = self._clock() - self._heard_at < TALK_S or bool(robot_sounds(engine) or engine.log.performing())
        return spoke or self._frame(_ASKING)

    def _busy(self) -> bool:
        """...или едет, или распоряжается оператор."""
        engine = self._engine()
        return self._frame(_HANDS_OFF) or self._talking() or self._moving() or bool(routes(engine) or trips_in_flight(engine._ports))


__all__ = ["ACT_WAIT_S", "AGAIN_S", "LaterTurns", "SAY_WAIT_S", "TOPIC"]
