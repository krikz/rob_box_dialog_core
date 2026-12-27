"""Поездка в одно место - вереница из одного шага: по дороге робот говорит и ждёт, как на маршруте (ADR-0165 §9.5).

Стенд HIL 27.12.2026: на «Робот, поезжай в холл» робот сказал «Еду в холл.» (06:21:05Z) и молчал две минуты, до «Приехал
на точку холл.» (06:23:24Z); на маршруте из двух мест в тот же час - не дольше 22 с. Слово владельца в Telegram (06:05Z)
на вопрос «пусть говорит по дороге, как на маршруте?» - «да».

LLM нет: ответы модели - заготовки, владельцы - заглушки (``stop_stand``, порты вереницы из
``test_adr0165_chain_company``).
"""

import asyncio

import pytest

from rob_box_dialog import action_chain as ac
from rob_box_dialog import knowledge as kn
from rob_box_dialog import phrases
from rob_box_dialog.address import SOURCE_TELEGRAM, VOICE, Addressed
from rob_box_dialog.command import ToolCall, parse
from rob_box_dialog.session import Session
from rob_box_dialog.turn import Answer, settle
from stop_stand import Road, engine_for, trip, until, words  # noqa: E402 — стенд рядом
from test_adr0165_chain_company import along, drive  # noqa: E402

PLAN = "Еду в холл."
HOLD = phrases.catalog()[kn.CHAIN_HOLD_PHRASE]


def ride(speech=PLAN, **extra):
    return Answer(parse({"speech": speech, "actions": [trip("холл", **extra)]}), "stub")


def said(ports):
    return [text for kind, text in ports.log if kind == "say"]


def rides(ports):
    return [(kind, name) for kind, name in ports.log if kind in ("go", "halt")]


@pytest.fixture(autouse=True)
def quick(monkeypatch):
    monkeypatch.setattr(kn, "TRIP_START_WINDOW_S", 0.05)
    monkeypatch.setattr(kn, "STOP_SPEECH_POLL_S", 0.01)


async def on_the_way(ports, session=None, source=VOICE):
    engine = engine_for(ports, session)
    await engine.run(Addressed("Робот, поезжай в холл", source))
    assert await until(lambda: ports.going is not None)
    return engine


# --- по дороге ----------------------------------------------------------------------------------------------------------


def test_robot_speaks_on_the_way_to_one_place(monkeypatch):
    """Две минуты езды: остаток пути словами, между ними - лицо, в конце - фраза тула."""
    monkeypatch.setattr(kn, "TRIP_START_WINDOW_S", 3.0)

    def by_speed(engine, ports):
        ports.trip_left = lambda: max(30.0 - ports.now() / 4, 0.1)

    ports = drive([ToolCall("navigate_to_waypoint", {"waypoint": "холл"})], {"холл": 120}, plan=PLAN, prepare=by_speed)
    assert ports.said[0][1] == PLAN and ports.said[-1] == (pytest.approx(120, abs=1), "Приехал.")
    told = [text for _, text in along(ports)]
    assert len(told) >= 3 and all("холл" in text for text in told) and "метров" in told[0]
    shown = sorted([at for at, _ in ports.said] + [at for at, _ in ports.faces])
    assert max(b - a for a, b in zip(shown, shown[1:])) <= kn.CHAIN_PAUSE_FACE_S + kn.CHAIN_AWKWARD_PAUSE_S + 1.0


def test_robot_waits_and_goes_on_to_the_same_place():
    async def main():
        ports = Road([ride()])
        engine = await on_the_way(ports)
        await engine.run(Addressed("Робот, подожди, пропусти человека", VOICE))
        await engine.run(Addressed("Робот, поехали", VOICE))
        assert await until(lambda: rides(ports)[-1] == ("go", "холл") and len(rides(ports)) == 3)
        ports.arrive()
        await settle(engine)
        return ports

    ports = asyncio.run(main())
    assert rides(ports) == [("go", "холл"), ("halt", ""), ("go", "холл")] and len(ports.asked) == 1
    plan, hold, go, arrived = said(ports)
    assert plan == PLAN and hold in HOLD and "холл" in go and arrived.startswith("Приехал")


def test_stop_on_the_way_says_one_word():
    async def main():
        ports = Road([ride()])
        engine = await on_the_way(ports)
        await engine.run(Addressed("Робот, не надо туда ехать, там никого нет", VOICE))
        await asyncio.wait_for(settle(engine), 2.0)
        return ports

    assert said(asyncio.run(main())) == [PLAN, "Остановился."], "куда ехали, человек знает"


def test_another_place_replaces_the_trip():
    async def main():
        ports = Road([ride(), Answer(parse({"speech": "Еду на кухню.", "actions": [trip("кухня")]}), "stub")])
        engine = await on_the_way(ports)
        first = ports.going
        await engine.run(Addressed("Робот, поезжай лучше на кухню", VOICE))
        assert await until(lambda: rides(ports)[-1] == ("go", "кухня"))
        first.set_result(("rejected", kn.NAV_PREEMPTED))
        await asyncio.sleep(0.02)
        ports.arrive()
        await settle(engine)
        return ports

    ports = asyncio.run(main())
    assert said(ports)[:2] == [PLAN, "Еду на кухню."] and len(said(ports)) == 3, "о снятой поездке не говорит"


# --- начало: обещание кода - когда поехал ---------------------------------------------------------------------------------


def test_code_promises_only_after_the_trip_has_started(monkeypatch):
    async def main(outcome):
        ports = Road([ride(speech=None)])
        engine = engine_for(ports)
        await engine.run(Addressed("Робот, поезжай в холл", VOICE))
        assert await until(lambda: ports.going is not None)
        if outcome is not None:
            ports.going.set_result(outcome)
        else:
            assert await until(lambda: said(ports))
            ports.arrive()
        await settle(engine)
        return said(ports)

    assert asyncio.run(main(None)) == ["Еду к точке холл.", "Приехал."]
    monkeypatch.setattr(kn, "TRIP_START_WINDOW_S", 3.0)  # отказ приходит сразу: окну сжиматься незачем
    refused = asyncio.run(main(("rejected", "lock_held")))
    assert len(refused) == 1 and "Руль занят" in refused[0], "отказал сразу - «Еду» не прозвучало"


def test_code_promises_as_soon_as_navigation_says_it_has_started(monkeypatch):
    """Робот 27.12.2026 17:27Z: цель принята через 0,1 с после просьбы, а «Еду к точке холл.» звучало через 3 с."""
    monkeypatch.setattr(kn, "TRIP_START_WINDOW_S", 30.0)
    monkeypatch.setattr(kn, "TRIP_START_POLL_S", 0.01)
    starts = [4]  # прежние поездки этого дня

    async def main():
        ports = Road([ride(speech=None)])
        ports.trip_starts = lambda: starts[0]
        engine = engine_for(ports)
        await engine.run(Addressed("Робот, поезжай в холл", VOICE))
        assert await until(lambda: ports.going is not None)
        await asyncio.sleep(0.05)
        assert said(ports) == [], "тул ещё может отказать - обещать рано"
        starts[0] += 1
        assert await until(lambda: said(ports))
        ports.arrive()
        await settle(engine)
        return said(ports)

    assert asyncio.run(main()) == ["Еду к точке холл.", "Приехал."]


# --- кому по-прежнему ----------------------------------------------------------------------------------------------------


@pytest.mark.parametrize("agent, source", [(kn.TEXT_CHANNEL_AGENT, SOURCE_TELEGRAM), ("personality", "operator")])
def test_chat_and_the_task_of_the_operator_ride_as_before(agent, source):
    """В чате ход виден текстом, а у вереницы задания оператора итог молчит и есть ход продолжения."""
    async def main():
        ports = Road([ride()])
        engine = engine_for(ports, Session(agent))
        running = asyncio.ensure_future(engine.run(Addressed("поезжай в холл", source)))
        assert await until(lambda: ports.going is not None)
        chains = len(engine.chains)
        ports.arrive()
        await running
        return chains

    assert asyncio.run(main()) == 0


@pytest.mark.parametrize("calls, alone", [
    ([ToolCall("navigate_to_waypoint", {"waypoint": "холл"})], True),
    ([ToolCall("navigate_to_coordinates", {"x": 1.0, "y": 2.0})], True),
    ([ToolCall(kn.MAP_ITEM_TRIP_TOOL, {"target": "Барсик"})], True),
    ([ToolCall(kn.FIND_TOOL, {"name": "Максим"})], True),
    ([ToolCall(kn.FOLLOW_TOOL, {})], False),
    ([ToolCall("move_direction", {"direction": "вперёд"})], False),
    ([ToolCall("navigate_to_waypoint", {"waypoint": "холл"}, say="Здравствуйте!")], False),
    ([ToolCall("navigate_to_waypoint", {"waypoint": name}) for name in ("холл", "кухня")], False),
])
def test_what_is_a_trip_to_one_place(calls, alone):
    assert ac.lone(ac.chain_of(calls)) is alone


def test_words_beside_the_trip_that_ask_go_the_old_way():
    """Вопрос рядом с поездкой держит ход: окно ответа открывает он."""
    async def main():
        ports = Road([Answer(parse({"ask": {"text": "Кого позвать?", "expects": "text"}, "actions": [trip("холл")]}), "stub"),
                      words("Хорошо.")])
        engine = engine_for(ports)
        running = asyncio.ensure_future(engine.run(Addressed("Робот, поезжай в холл", VOICE)))
        assert await until(lambda: ports.going is not None)
        chains = len(engine.chains)
        ports.arrive()
        await running
        return chains

    assert asyncio.run(main()) == 0
