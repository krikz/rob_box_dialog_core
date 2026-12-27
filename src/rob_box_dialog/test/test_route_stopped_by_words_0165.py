"""Маршрут останавливают словами, которых в Tier-1 нет: «дальше не надо», «отбой» (ADR-0165 §6, §7).

Живая модель на сухом стенде 27.12.2026: на «всё, дальше не надо» в пути она звала ``stop_navigation``, поездка снималась,
а робот говорил два раза подряд - «Останавливаюсь.» и «Не доехал: столовая. Не доехал до точки столовая: движение
отменили. Дальше не еду: …», упрёком за то, о чём попросили. На остановке стопа в срезе не было вовсе: «не надо туда
ехать» маршрут не останавливало.

LLM нет: ответы модели - заготовки, владельцы - заглушки (``stop_stand``).
"""

import asyncio

import pytest

from rob_box_dialog import action_chain as ac
from rob_box_dialog import knowledge as kn
from rob_box_dialog import phrases
from rob_box_dialog.address import STOP_REPLY, VOICE, Addressed
from rob_box_dialog.command import ToolCall, parse
from rob_box_dialog.respond import ActionResult
from rob_box_dialog.turn import Answer, route_waits, settle
from stop_stand import TRIP, Ports, engine_for, trip, until, words  # noqa: E402 — стенд рядом

BRIEF = "Предложи печенье тем, кто в кабинете."
PITCH = "Здравствуйте! Печенье к чаю не желаете?"
PLAN = "Объеду оба кабинета."
CONFIRMED = phrases.text("motion.stop.confirmed")
IDLE = phrases.text("motion.stop.idle")


def route(*names, brief=None):
    return Answer(parse({"speech": PLAN, "actions": [trip(name, brief) for name in names]}), "stub")


def stop():
    return Answer(parse({"actions": [{"tool": kn.STOP_TOOL}]}), "stub")


class Road(Ports):
    """Поездка идёт, пока её не отпустят (``arrive``) или не снимет стоп: тогда она отвечает раньше самого стопа, как
    Nav2. ``halt`` - исход тула стопа."""

    def __init__(self, answers, halt=("done", None), **kwargs):
        super().__init__(answers, **kwargs)
        self.halt, self.going = halt, None

    def trips_in_flight(self):
        return () if self.going is None else (type("Trip", (), {"tool": TRIP, "args": {"waypoint": "в пути"}})(),)

    async def execute(self, actions, snapshot, turn_id):
        [call] = actions if len(actions) == 1 else [None]
        if call is not None and call.tool == TRIP:
            self.log.append(("go", call.args["waypoint"]))
            self.going = asyncio.get_running_loop().create_future()
            status, reason = await self.going
            self.going = None
            return [self.result(call, snapshot, turn_id, status, reason, {**call.args, kn.NAV_TARGET_FIELD: call.args["waypoint"]})]
        if call is not None and call.tool == kn.STOP_TOOL:
            self.log.append(("halt", ""))
            moving = self.going is not None
            if moving and self.halt[0] == "done":
                self.going.set_result(("rejected", kn.NAV_CANCELED))
                await asyncio.sleep(0.02)
            outcome = kn.STOP_CONFIRMED if moving else kn.STOP_IDLE
            return [self.result(call, snapshot, turn_id, *self.halt, {kn.NAV_OUTCOME_FIELD: outcome})]
        return await super().execute(actions, snapshot, turn_id)

    @staticmethod
    def result(call, snapshot, turn_id, status, reason, data):
        return ActionResult(f"{turn_id}/0", snapshot.epoch, snapshot.agent, call.tool, kn.TOOL_CLASSES[call.tool], status,
                            reason, data)

    def arrive(self):
        self.going.set_result(("done", None))


def said(ports):
    return [text for kind, text in ports.log if kind == "say"]


def gone(ports):
    return [name for kind, name in ports.log if kind == "go"]


async def on_the_way(ports, source=VOICE):
    engine = engine_for(ports)
    await engine.run(Addressed("Робот, объедь кабинеты сто один и сто два", source))
    assert await until(lambda: ports.going is not None)
    return engine


# --- в пути ---------------------------------------------------------------------------------------------------------


def test_own_words_on_the_way_stop_the_route_with_one_phrase():
    async def main():
        ports = Road([route("кабинет 101", "кабинет 102"), stop()])
        engine = await on_the_way(ports)
        await engine.run(Addressed("Робот, всё, дальше не надо", VOICE))
        await asyncio.wait_for(settle(engine), 2.0)
        return ports

    ports = asyncio.run(main())
    assert gone(ports) == ["кабинет 101"]
    assert said(ports) == [PLAN, "Остановился. Не доехал: кабинет 101. Не стал: кабинет 102."]


def test_stop_that_navigation_did_not_confirm_is_said_and_the_rest_is_not_started():
    """Отмену Nav2 не подтвердил: поездка доживает сама, но дальше робот не едет, и о сомнении говорит честно."""
    async def main():
        ports = Road([route("кабинет 101", "кабинет 102"), stop()], halt=("rejected", "no_response"))
        engine = await on_the_way(ports)
        await engine.run(Addressed("Робот, всё, дальше не надо", VOICE))
        ports.arrive()
        await asyncio.wait_for(settle(engine), 2.0)
        return ports

    ports = asyncio.run(main())
    assert gone(ports) == ["кабинет 101"]
    assert said(ports) == [PLAN, phrases.text(kn.STOP_FAILED_KEY), "Остановился. Доехал: кабинет 101. Не стал: кабинет 102."]


def test_task_of_the_operator_is_stopped_with_the_phrase_of_the_tool():
    """Итог вереницы задания оператора не звучит (``CHAIN_QUIET_SOURCES``) - отвечает сам стоп."""
    async def main():
        ports = Road([route("кабинет 101", "кабинет 102"), stop()])
        engine = await on_the_way(ports, source=kn.TASK_SOURCE)
        await engine.run(Addressed("Робот, всё, дальше не надо", VOICE))
        await asyncio.wait_for(settle(engine), 2.0)
        return ports

    ports = asyncio.run(main())
    assert gone(ports) == ["кабинет 101"] and said(ports)[-1] == CONFIRMED


def test_single_trip_is_stopped_as_before():
    async def main():
        ports = Road([Answer(parse({"actions": [{"tool": kn.STOP_TOOL}]}), "stub")])
        engine = engine_for(ports)
        await engine.run(Addressed("Робот, остановись", VOICE))
        return ports

    assert said(asyncio.run(main())) in ([IDLE], [])


# --- на остановке ---------------------------------------------------------------------------------------------------


@pytest.fixture
def quick(monkeypatch):
    monkeypatch.setattr(kn, "STOP_REPLY_WINDOW_S", 5.0)
    monkeypatch.setattr(kn, "STOP_REPLY_WINDOW_AFTER_WORDS_S", 5.0)
    monkeypatch.setattr(kn, "STOP_REPLY_STT_LAG_S", 0.0)
    monkeypatch.setattr(kn, "STOP_SPEECH_POLL_S", 0.01)


async def at_the_stop(ports):
    """Маршрут до слов робота в кабинете: окно ответа открыто."""
    engine = await on_the_way(ports)
    ports.arrive()
    assert await until(lambda: engine.session.snapshot.top(kn.STOP_TALK_SCENE) is not None)
    return engine


@pytest.mark.parametrize("source, words_of_a_person", [
    (STOP_REPLY, "Не надо туда ехать, там никого нет"), (VOICE, "Робот, дальше не езди"),
])
def test_words_at_a_stop_stop_the_route(quick, source, words_of_a_person):
    async def main():
        ports = Road([route("кабинет 101", "кабинет 102", brief=BRIEF), words(PITCH), stop()])
        engine = await at_the_stop(ports)
        waits = route_waits(engine)
        await engine.run(Addressed(words_of_a_person, source))
        await asyncio.wait_for(settle(engine), 2.0)
        return waits, ports

    waits, ports = asyncio.run(main())
    assert waits and gone(ports) == ["кабинет 101"]
    arrival, reply = ports.asked[1][1], ports.asked[2][1]
    assert kn.STOP_TOOL not in arrival, "ход по приезде своего маршрута не отменяет"
    assert kn.STOP_TOOL in reply
    assert said(ports) == [PLAN, PITCH, "Остановился. Не стал: кабинет 102."]


def test_last_stop_has_nothing_to_cancel(quick, monkeypatch):
    """После последней поездки ехать некуда: стоп в срезе ответа не нужен, «поеду дальше» - уже неправда."""
    async def main():
        last = Answer(parse({"speech": PLAN, "actions": [
            trip("склад", BRIEF), {"tool": "delete_waypoint", "args": {"name": "старая точка"}}]}), "stub")
        ports = Road([last, words(PITCH), words("До свидания!")])
        engine = await at_the_stop(ports)
        waits = route_waits(engine)
        monkeypatch.setattr(kn, "STOP_REPLY_WINDOW_AFTER_WORDS_S", 0.0)
        await engine.run(Addressed("Нет, спасибо", STOP_REPLY))
        await asyncio.wait_for(settle(engine), 2.0)
        return waits, ports

    waits, ports = asyncio.run(main())
    assert not waits and kn.STOP_TOOL not in ports.asked[2][1]


# --- причина в итоге ------------------------------------------------------------------------------------------------


@pytest.mark.parametrize("why, told", [
    (phrases.text("motion.not_reached.goal_stalled", target="205"), "К ней не пробраться — остановился."),
    (phrases.text("motion.rejected.aborted"), "Навигация прервалась."),
    (phrases.text("motion.not_reached.unknown_target", target="205"), "Не знаю точку 205."),
])
def test_reason_does_not_say_again_that_the_robot_did_not_arrive(why, told):
    """Стенд 23.12.2026 22:48Z: «Не доехал: аудитория 205. Не доехал до точки аудитория 205: к ней не пробраться …»."""
    chain = ac.chain_of([ToolCall(TRIP, {"waypoint": name}) for name in ("205", "206")])
    outcomes = [ac.StepOutcome(chain.steps[0], "rejected", note=why), ac.StepOutcome(chain.steps[1], kn.CHAIN_STEP_SKIPPED)]
    assert ac.summary(outcomes) == f"Не доехал: 205. {told} Дальше не еду: 206."
