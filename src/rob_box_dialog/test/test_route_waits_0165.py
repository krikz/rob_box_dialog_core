"""Маршрут умеет ждать: «подожди» и «поехали» (ADR-0165 §9.2).

Живая модель на сухом стенде 27.12.2026. «Подожди, пропусти человека» в дороге - стоп маршрута: «Остановился. Не доехал:
столовая. Не стал: …», а на «поехали дальше» она раз из восьми вспоминала только первое место. На остановке обещала
подождать - и через шесть секунд уезжала. Теперь маршрут не кончается, а ждёт: в дороге - до «поехали», на остановке -
дольше ждёт ответа; не позвали и не ответили - едет дальше сам.

LLM нет: ответы модели - заготовки, владельцы - заглушки (``stop_stand``).
"""

import asyncio
import time

import pytest

from rob_box_dialog import knowledge as kn
from rob_box_dialog import phrases
from rob_box_dialog.address import STOP_REPLY, VOICE, Addressed
from rob_box_dialog.command import Busy, Command, Invalid, current_form, parse, validate
from rob_box_dialog.route_words import only_waiting, says_it_waits, told_to_go_on, told_to_wait
from rob_box_dialog.turn import Answer, settle
from stop_stand import Road, engine_for, trip, until, words  # noqa: E402 — стенд рядом

BRIEF = "Предложи газету тем, кто в кабинете."
PITCH = "Здравствуйте! Газету не желаете?"
PLAN = "Объеду кабинеты."
HOLD = phrases.catalog()[kn.CHAIN_HOLD_PHRASE]
HOLD_STOP = phrases.catalog()[kn.CHAIN_HOLD_STOP_PHRASE]


def go_on(place):
    return [text.format(items=place) for text in phrases.catalog()[kn.CHAIN_GO_ON_PHRASE]]


def route(*names, brief=None):
    return Answer(parse({"speech": PLAN, "actions": [trip(name, brief) for name in names]}), "stub")


def said(ports):
    return [text for kind, text in ports.log if kind == "say"]


def rides(ports):
    return [(kind, name) for kind, name in ports.log if kind in ("go", "halt")]


@pytest.fixture(autouse=True)
def quick(monkeypatch):
    monkeypatch.setattr(kn, "STOP_REPLY_WINDOW_S", 0.3)
    monkeypatch.setattr(kn, "STOP_REPLY_WINDOW_AFTER_WORDS_S", 0.0)
    monkeypatch.setattr(kn, "STOP_REPLY_STT_LAG_S", 0.0)
    monkeypatch.setattr(kn, "STOP_SPEECH_POLL_S", 0.01)
    monkeypatch.setattr(kn, "ROUTE_HOLD_S", 5.0)


async def on_the_way(ports):
    engine = engine_for(ports)
    await engine.run(Addressed("Робот, объедь кабинеты", VOICE))
    assert await until(lambda: ports.going is not None)
    return engine


async def at_the_stop(ports):
    engine = await on_the_way(ports)
    ports.arrive()
    assert await until(lambda: engine.session.snapshot.top(kn.STOP_TALK_SCENE) is not None)
    return engine


async def drive_on(ports, engine):
    rest = asyncio.ensure_future(settle(engine))
    while not rest.done():
        if ports.going is not None and not ports.going.done():
            ports.arrive()
        await asyncio.sleep(0.005)
    await rest


# --- в дороге ---------------------------------------------------------------------------------------------------------


def test_robot_waits_on_the_way_and_goes_on_to_the_same_place():
    async def main():
        ports = Road([route("кабинет 101", "кабинет 102")])
        engine = await on_the_way(ports)
        await engine.run(Addressed("Робот, подожди, пропусти человека", VOICE))
        await asyncio.sleep(0.1)
        stands = rides(ports)
        await engine.run(Addressed("Робот, поехали дальше", VOICE))
        await drive_on(ports, engine)
        return stands, ports

    stands, ports = asyncio.run(main())
    assert stands == [("go", "кабинет 101"), ("halt", "")], "стоит и ждёт"
    assert rides(ports)[2:] == [("go", "кабинет 101"), ("go", "кабинет 102")]
    assert len(ports.asked) == 1, "ни «подожди», ни «поехали» модель не ждут"
    plan, hold, go, result = said(ports)
    assert plan == PLAN and hold in HOLD and go in go_on("кабинет 101")
    assert result == "Готово. Доехал: кабинет 101, кабинет 102."


def test_nobody_calls_and_the_robot_goes_on_by_itself(monkeypatch):
    monkeypatch.setattr(kn, "ROUTE_HOLD_S", 0.2)

    async def main():
        ports = Road([route("кабинет 101", "кабинет 102")])
        engine = await on_the_way(ports)
        began = time.monotonic()
        await engine.run(Addressed("Робот, подожди минутку", VOICE))
        assert await until(lambda: len(rides(ports)) == 3)
        waited = time.monotonic() - began
        await drive_on(ports, engine)
        return waited, ports

    waited, ports = asyncio.run(main())
    assert waited >= 0.2 and rides(ports)[2] == ("go", "кабинет 101")
    assert said(ports)[2] in go_on("кабинет 101"), "и говорит, что поехал"


def test_robot_that_waits_is_stopped_as_usual():
    async def main():
        ports = Road([route("кабинет 101", "кабинет 102")])
        engine = await on_the_way(ports)
        await engine.run(Addressed("Робот, подожди", VOICE))
        await engine.run(Addressed("Робот, стоп", VOICE))
        await asyncio.wait_for(settle(engine), 2.0)
        return ports

    ports = asyncio.run(main())
    assert rides(ports) == [("go", "кабинет 101"), ("halt", "")]
    assert said(ports)[-1] == "Остановился. Не доехал: кабинет 101. Не стал: кабинет 102."


def test_place_is_skipped_while_the_robot_waits():
    async def main():
        ports = Road([route("кабинет 101", "кабинет 102"), words("Хорошо, туда не поеду.")])
        engine = await on_the_way(ports)
        await engine.run(Addressed("Робот, подожди", VOICE))
        await engine.run(Addressed("Робот, сто первый пропусти, там закрыто", VOICE))
        await engine.run(Addressed("Робот, поехали", VOICE))
        await drive_on(ports, engine)
        return ports

    assert rides(asyncio.run(main())) == [("go", "кабинет 101"), ("halt", ""), ("go", "кабинет 102")]


def test_question_beside_the_request_goes_to_the_model_that_knows_the_robot_waits():
    async def main():
        ports = Road([route("кабинет 101", "кабинет 102"), words("Газету я везу.")])
        engine = await on_the_way(ports)
        await engine.run(Addressed("Робот, погоди, а что ты везёшь?", VOICE))
        waits = [name for kind, name in rides(ports) if kind == "go"]
        await engine.run(Addressed("Робот, поехали", VOICE))
        await drive_on(ports, engine)
        return waits, ports

    waits, ports = asyncio.run(main())
    assert waits == ["кабинет 101"] and said(ports)[1] == "Газету я везу."
    asked = ports.asked[1][0][-1]["content"].splitlines()[-1]
    assert asked.endswith(kn.ROUTE_HELD_NOTE.format(places="кабинет 101, кабинет 102"))


def test_another_place_while_the_robot_waits_needs_the_trip():
    """Сухой стенд 27.12.2026: «поезжай лучше сразу в холл» - «Хорошо, тогда еду сразу в холл.» без поездки, и через
    минуту робот поехал по старому маршруту. Куда робот поедет сам, проверка знает от хода."""
    async def main():
        ports = Road([route("кабинет 101", "кабинет 102"), words("Хорошо, тогда еду сразу в холл.")])
        ports.waypoints = lambda: ("кабинет 101", "кабинет 102", "холл")
        forms, ask = [], ports.ask

        async def asked(messages, tools, timeout_s):
            forms.append(current_form())
            return await ask(messages, tools, timeout_s)

        ports.ask = asked
        engine = await on_the_way(ports)
        await engine.run(Addressed("Робот, подожди", VOICE))
        await engine.run(Addressed("Робот, поезжай лучше сразу в холл", VOICE))
        await engine.run(Addressed("Робот, стоп", VOICE))
        await settle(engine)
        return forms

    first, second = asyncio.run(main())
    assert first.heading == () and second.heading == ("кабинет 101",)
    tools = [*kn.TOOLS_ALWAYS, "navigate_to_waypoint"]
    lie = Command(speech="Хорошо, тогда еду сразу в холл.")
    bad = validate(lie, tools, busy=Busy(driving=True), form=second)
    assert isinstance(bad, Invalid) and bad.reason == kn.VIOLATION_DONE_CLAIM and "холл" in bad.detail
    for honest in ("Поедем в кабинет 101, потом в холл.", "Еду в кабинет 101.", "Дальше еду в холл."):
        assert isinstance(validate(Command(speech=honest), tools, busy=Busy(driving=True), form=second), Command)


# --- на остановке ---------------------------------------------------------------------------------------------------


def test_robot_waits_at_a_stop_for_the_answer():
    """«Погоди минутку» после вопроса робота: окно ответа не закрывается через секунды, фраза без имени в нём - ответ."""
    async def main():
        ports = Road([route("кабинет 101", "кабинет 102", brief=BRIEF), words(PITCH), words("Держите, спасибо!"),
                      words(PITCH)])
        engine = await at_the_stop(ports)
        await engine.run(Addressed("Погоди минутку", STOP_REPLY))
        await asyncio.sleep(0.5)  # обычное окно давно вышло
        waits = rides(ports), engine.session.snapshot.top(kn.STOP_TALK_SCENE) is not None
        await engine.run(Addressed("Вот, нашёл мелочь, давайте одну", STOP_REPLY))
        began = time.monotonic()
        await drive_on(ports, engine)
        return waits, time.monotonic() - began, ports

    waits, rest_s, ports = asyncio.run(main())
    assert waits == ([("go", "кабинет 101")], True)
    assert said(ports)[2] in HOLD_STOP and said(ports)[3] == "Держите, спасибо!"
    assert rest_s < 3.0, "дождались - дальше ждать пять секунд незачем"


def test_robot_that_promised_to_wait_waits():
    async def main():
        ports = Road([route("кабинет 101", "кабинет 102", brief=BRIEF), words(PITCH), words("Конечно, подожду!"),
                      words(PITCH)])
        engine = await at_the_stop(ports)
        await engine.run(Addressed("Сейчас, кошелёк в куртке", STOP_REPLY))
        await asyncio.sleep(0.5)
        waits = rides(ports)
        await engine.run(Addressed("Робот, поехали", VOICE))
        await drive_on(ports, engine)
        return waits, ports

    waits, ports = asyncio.run(main())
    assert waits == [("go", "кабинет 101")] and rides(ports)[1] == ("go", "кабинет 102")


def test_go_on_at_a_stop_does_not_wait_for_more_answers(monkeypatch):
    monkeypatch.setattr(kn, "STOP_REPLY_WINDOW_AFTER_WORDS_S", 5.0)

    async def main():
        ports = Road([route("кабинет 101", "кабинет 102", brief=BRIEF), words(PITCH), words(PITCH)])
        engine = await at_the_stop(ports)
        began = time.monotonic()
        await engine.run(Addressed("Ну всё, поехали дальше", STOP_REPLY))
        assert await until(lambda: rides(ports)[-1] == ("go", "кабинет 102"))
        gone_in, asked = time.monotonic() - began, len(ports.asked)
        await drive_on(ports, engine)
        return gone_in, asked, ports

    gone_in, asked, ports = asyncio.run(main())
    assert gone_in < 2.0 and asked == 2 and said(ports)[2] in go_on("кабинет 102")


# --- слова ------------------------------------------------------------------------------------------------------------


@pytest.mark.parametrize("text, alone", [
    ("подожди", True), ("подожди минутку, пожалуйста", True), ("подожди, пропусти человека", True),
    ("постой тут, не едь", True), ("погоди, кошелёк найду", False), ("подожди, а сколько времени", False),
])
def test_request_to_wait_is_heard(text, alone):
    assert told_to_wait(text) and only_waiting(text) is alone


@pytest.mark.parametrize("text", ["не жди", "я подожду", "поехали", "стой", ""])
def test_other_words_do_not_ask_to_wait(text):
    assert not told_to_wait(text)


@pytest.mark.parametrize("text, going", [
    ("поехали", True), ("поехали дальше", True), ("ну всё, можно ехать", True), ("давай, поезжай дальше", True),
    ("продолжай маршрут", True), ("поехали в холл", False), ("поехали обедать", False), ("не едь", False),
    ("не надо ехать", False), ("можно", False), ("дальше", False), ("", False),
])
def test_call_to_go_on_is_heard(text, going):
    assert told_to_go_on(text) is going


def test_promise_to_wait_is_heard():
    assert says_it_waits("Конечно, подожду!") and not says_it_waits("Вас ждут в мастерской.")
