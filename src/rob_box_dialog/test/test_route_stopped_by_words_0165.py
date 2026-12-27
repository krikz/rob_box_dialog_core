"""Маршрут слушает человека: «дальше не надо», «не надо туда ехать», «поезжай лучше в холл» (ADR-0165 §6, §7, §9.2).

Живая модель на сухом стенде 27.12.2026. На «всё, дальше не надо» в пути она звала ``stop_navigation``, поездка снималась,
а робот говорил два раза подряд - «Останавливаюсь.» и «Не доехал: столовая. Не доехал до точки столовая: движение
отменили. Дальше не еду: …», упрёком за то, о чём попросили. На остановке стопа в срезе не было вовсе: «не надо туда
ехать» - «Понял, не поеду» - и поехал. «Поезжай лучше в холл» там же - поехал, а через минуту прежний маршрут увёз
робота обратно.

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
from rob_box_dialog.route_words import says_it_stays, told_not_to_go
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
            mine = self.going = asyncio.get_running_loop().create_future()
            status, reason = await mine
            self.going = None if self.going is mine else self.going  # вытеснили - едет уже другая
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
    (STOP_REPLY, "Спасибо, на этом закончим"), (VOICE, "Робот, на этом закончим"),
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


def test_ban_on_driving_stops_the_route_without_the_model(quick):
    """«Не надо туда ехать, там никого нет» - запрет глаголом езды: стоп кодом, модель не зовётся."""
    async def main():
        ports = Road([route("кабинет 101", "кабинет 102", brief=BRIEF), words(PITCH)])
        engine = await at_the_stop(ports)
        await engine.run(Addressed("Не надо туда ехать, там никого нет", STOP_REPLY))
        await asyncio.wait_for(settle(engine), 2.0)
        return ports

    ports = asyncio.run(main())
    assert len(ports.asked) == 2 and gone(ports) == ["кабинет 101"]
    assert said(ports) == [PLAN, PITCH, "Остановился. Не стал: кабинет 102."]


def test_robot_that_promised_to_stay_does_not_go(quick):
    """Модель сказала «не поеду», а стоп не позвала: слово держит код, а итог поверх него не звучит."""
    async def main():
        ports = Road([route("кабинет 101", "кабинет 102", brief=BRIEF), words(PITCH), words("Понял, не поеду. Спасибо!")])
        engine = await at_the_stop(ports)
        await engine.run(Addressed("Там сейчас никого, все ушли", STOP_REPLY))
        await asyncio.wait_for(settle(engine), 2.0)
        return ports

    ports = asyncio.run(main())
    assert gone(ports) == ["кабинет 101"] and said(ports) == [PLAN, PITCH, "Понял, не поеду. Спасибо!"]


def test_model_knows_where_the_robot_goes_by_itself(quick):
    """«А дальше ты куда?» - из пометки кода; после «стоп» её нет: маршрут кончился. Ходу по приезде она не нужна."""
    async def main():
        ports = Road([route("кабинет 101", "кабинет 102", "холл", brief=BRIEF), words(PITCH), words("В сто второй."),
                      words("Час дня.")])
        engine = await at_the_stop(ports)
        await engine.run(Addressed("Робот, а дальше ты куда?", VOICE))
        await engine.run(Addressed("Робот, стоп", VOICE))
        await engine.run(Addressed("Робот, который час?", VOICE))
        await asyncio.wait_for(settle(engine), 2.0)
        return [messages[-1]["content"].splitlines()[-1] for messages, _ in ports.asked]

    _, arrival, ahead, after = asyncio.run(main())
    assert ahead == "Робот, а дальше ты куда? " + kn.ROUTE_AHEAD_NOTE.format(
        places="кабинет 102, холл", amend=kn.ROUTE_AMEND_NOTE)
    assert after == "Робот, который час?" and arrival == kn.STOP_NOTE.format(place="кабинет 101", brief=BRIEF)


# --- «поезжай лучше в холл» -----------------------------------------------------------------------------------------


def test_new_trip_at_a_stop_ends_the_old_route(quick):
    async def main():
        elsewhere = Answer(parse({"actions": [trip("холл")]}), "stub")
        ports = Road([route("кабинет 101", "кабинет 102", brief=BRIEF), words(PITCH), elsewhere])
        engine = await at_the_stop(ports)
        turn = asyncio.ensure_future(engine.run(Addressed("Робот, поезжай лучше в холл", VOICE)))
        assert await until(lambda: gone(ports)[-1] == "холл")
        ports.arrive()
        await turn
        await asyncio.wait_for(settle(engine), 2.0)
        return ports

    ports = asyncio.run(main())
    assert gone(ports) == ["кабинет 101", "холл"], "прежний маршрут не увозит робота обратно"
    assert not [text for text in said(ports) if "102" in text], "и не говорит, что не доехал"


def test_route_is_amended_by_a_new_command_with_all_the_places():
    """«Сто второй пропусти» в пути: модель видит все места маршрута с нынешним и присылает их заново, без пропущенного;
    вопроса «Поехать: …?» нет, хотя глагола езды в просьбе тоже нет."""
    async def main():
        ports = Road([route("кабинет 101", "кабинет 102", "холл"), route("кабинет 101", "холл")])
        engine = await on_the_way(ports)
        old = ports.going
        await engine.run(Addressed("Робот, кабинет сто два пропусти", VOICE))
        assert await until(lambda: len(gone(ports)) == 2)
        old.set_result(("rejected", kn.NAV_PREEMPTED))
        ports.arrive()
        assert await until(lambda: len(gone(ports)) == 3)
        ports.arrive()
        await asyncio.wait_for(settle(engine), 2.0)
        return ports

    ports = asyncio.run(main())
    asked = ports.asked[1][0][-1]["content"].splitlines()[-1]
    assert asked.endswith(kn.ROUTE_AHEAD_NOTE.format(places="кабинет 101, кабинет 102, холл", amend=kn.ROUTE_AMEND_NOTE))
    assert gone(ports) == ["кабинет 101", "кабинет 101", "холл"]
    assert said(ports) == [PLAN, PLAN, "Готово. Доехал: кабинет 101, холл."]


def test_amend_at_a_stop_drives_without_a_question(quick):
    async def main():
        rest = Answer(parse({"speech": "Сто второй пропускаю.", "actions": [trip("холл")]}), "stub")
        ports = Road([route("кабинет 101", "кабинет 102", "холл", brief=BRIEF), words(PITCH), rest])
        engine = await at_the_stop(ports)
        turn = asyncio.ensure_future(engine.run(Addressed("Робот, кабинет сто два пропусти, там закрыто", VOICE)))
        assert await until(lambda: gone(ports)[-1] == "холл")
        ports.arrive()
        await turn
        await asyncio.wait_for(settle(engine), 2.0)
        return ports

    ports = asyncio.run(main())
    assert gone(ports) == ["кабинет 101", "холл"]
    assert not [text for text in said(ports) if "Скажи «да»" in text]


def test_new_route_on_the_way_ends_the_old_one_quietly():
    """Nav2 вытесняет прежнюю цель новой: о ней скажет новая поездка, а не упрёк «Не доехал: …»."""
    async def main():
        ports = Road([route("кабинет 101", "кабинет 102"), route("холл", "склад")])
        engine = await on_the_way(ports)
        old = ports.going
        await engine.run(Addressed("Робот, поезжай лучше в холл, потом на склад", VOICE))
        old.set_result(("rejected", kn.NAV_PREEMPTED))
        for place in ("холл", "склад"):
            assert await until(lambda: ports.going is not None and gone(ports)[-1] == place)
            ports.arrive()
            assert await until(lambda: ports.going is None or gone(ports)[-1] != place)
        await asyncio.wait_for(settle(engine), 2.0)
        return ports

    ports = asyncio.run(main())
    assert gone(ports) == ["кабинет 101", "холл", "склад"]
    assert said(ports) == [PLAN, PLAN, "Готово. Доехал: холл, склад."]


# --- слова ------------------------------------------------------------------------------------------------------------


@pytest.mark.parametrize("text", [
    "Не надо туда ехать, там никого нет", "Робот, дальше не езди", "Туда не езди, постой с нами", "Ехать туда не нужно",
    "Робот, не едь никуда", "Не стоит туда ходить", "Робот, не поезжай дальше",
])
def test_ban_on_driving_is_heard(text):
    assert told_not_to_go(text)


@pytest.mark.parametrize("text", [
    "Не надо", "Дальше не надо", "Не надо мне газет", "Робот, не едь так быстро", "Не надо было туда ехать",
    "Туда не езди, поезжай в холл", "Не надо туда ехать, лучше в холл", "Поезжай дальше", "Не уходи", "Нет, спасибо", "",
])
def test_other_words_are_left_to_the_model(text):
    assert not told_not_to_go(text)


@pytest.mark.parametrize("text, stays", [
    ("Понял, не поеду. Спасибо, что сказали!", True), ("Хорошо, остаюсь с вами.", True), ("Никуда не еду.", True),
    ("Туда не поеду, поеду в холл.", False), ("Пока не поеду, жду ответа.", False), ("Еду дальше, хорошего дня!", False),
    ("Рад, что всё хорошо.", False), ("", False),
])
def test_promise_to_stay_is_heard(text, stays):
    assert says_it_stays(text) is stays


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
