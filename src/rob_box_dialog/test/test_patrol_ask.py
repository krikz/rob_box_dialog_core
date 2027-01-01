"""Обход: «обойди дом», «проверь окна», «выключен ли свет на кухне?» - слова, срез, вопрос «Поехать?» и фразы.

Тул робота ``patrol`` объезжает точки карты, оглядывается на каждой и возвращается; доклад строит сам - ``summary``.
"""

import asyncio
from types import SimpleNamespace

import pytest

from rob_box_dialog import action_chain as ac
from rob_box_dialog import knowledge as kn
from rob_box_dialog import phrases, tools_view, trip_ask
from rob_box_dialog import turn as turn_module
from rob_box_dialog.address import VOICE, Addressed
from rob_box_dialog.command import Command, ToolCall, parse, unkept_done_claims
from rob_box_dialog.deadline import TurnDeadline
from rob_box_dialog.owners import OWNERS
from rob_box_dialog.session import Session
from rob_box_dialog.tools_view import asked_trip_tools, patrol_named, rides
from rob_box_dialog.turn import Answer, _Turn, offered_tools, settle
from rob_box_dialog.words import done_claims
from stop_stand import Road, engine_for, until  # noqa: E402 - стенд рядом

PATROL, TRIP = kn.PATROL_TOOL, "navigate_to_waypoint"
ASKED = (
    "Робот, обойди дом", "сделай обход", "сходи в обход по комнатам", "обойди все комнаты и доложи", "проверь окна и свет",
    "пройдись, проверь, закрыты ли окна", "закрыты ли окна на кухне", "выключен ли свет в спальне", "горит ли свет на кухне",
    "посмотри, не забыл ли я выключить свет", "не протекло ли где-нибудь", "можешь обойти дом?", "дома всё в порядке?",
    "пройдись по комнатам, глянь, всё ли в порядке", "посмотри и запомни, где что лежит", "запомни, что где лежит",
    "осмотри квартиру", "сделай круг по дому", "объедь все комнаты", "проверь дом", "проверь, всё ли в порядке", "всё ли выключено?",
    "посмотри, всё ли дома нормально", "пройдись по комнатам",
)
OTHER = (
    "поезжай на кухню", "закрой окно", "напомни закрыть окно", "выключи свет", "сделай свет поярче", "посмотри в окно",
    "что за окном?", "Света забыла телефон", "расскажи про окна роста", "у нас окно открыто, дует", "у тебя всё в порядке?",
    "запомни, что где-то лежит мой паспорт", "где что лежит?", "проверь домашнее задание", "объедь холл и кухню", "нарисуй круг",
    "у меня всё нормально", "осмотрись", "проверь связь",
)


class Rooms(Road):
    """Обход идёт, пока его не отпустят: ``going`` - ``(статус, причина, данные тула)``."""

    async def execute(self, actions, snapshot, turn_id):
        if [call.tool for call in actions] != [PATROL]:
            return await super().execute(actions, snapshot, turn_id)
        self.going = asyncio.get_running_loop().create_future()
        status, reason, data = await self.going
        self.going = None
        return [self.result(actions[0], snapshot, turn_id, status, reason, data)]


@pytest.fixture
def visible(monkeypatch):
    """Обход у агента, как у робота: в каталоге пакета он скрыт (видимость - данные робота)."""
    for module in (tools_view, turn_module):
        tools_for = module.tools_for
        monkeypatch.setattr(
            module, "tools_for", lambda spec, owners=None, known=tools_for: (*known(spec, owners), PATROL)
        )


def slice_of(text):
    """Тулы хода сверх всегда-видимых, по порядку."""
    ports = SimpleNamespace(map_items=lambda: None, trips_in_flight=lambda: ())
    session = Session("personality", owners=OWNERS)
    engine = SimpleNamespace(session=session, _ports=ports, chains={})
    offered = offered_tools(engine, _Turn("t1", 0, text, VOICE, TurnDeadline(60.0)), session.snapshot, ())
    names = [tool.name for tool in offered]
    assert len(names) <= kn.TOOLS_VISIBLE_MAX and len(set(names)) == len(names)
    return [name for name in names if name not in kn.TOOLS_ALWAYS]


# --- слова ----------------------------------------------------------------------------------------------------------------


@pytest.mark.parametrize("text", ASKED)
def test_a_patrol_is_asked_for(visible, text):
    assert patrol_named(text)
    assert slice_of(text)[0] == PATROL, "первым: на «обойди дом» тулы езды занимают срез"
    assert PATROL in asked_trip_tools(text), "едет без вопроса «Поехать: …?»"
    assert rides(text), "отложенный обход ждёт, пока отключат провод зарядки"


@pytest.mark.parametrize("text", OTHER)
def test_windows_and_light_are_talked_about_without_a_patrol(visible, text):
    assert not patrol_named(text) and PATROL not in slice_of(text)


def test_the_trip_to_a_place_stays_in_the_slice(visible):
    assert TRIP in slice_of("обойди дом и вернись на кухню")
    assert TRIP not in slice_of("закрыты ли окна"), "просили обойти, а не поехать в одно место"


# --- вопрос «Поехать?» ------------------------------------------------------------------------------------------------------


def test_an_unasked_patrol_is_offered():
    offered = parse({"actions": [{"tool": PATROL, "args": {}}]})
    assert trip_ask.targets(offered) == (kn.TRIP_ASK_PATROL,)
    assert "обход" in trip_ask.question(offered)
    one = parse({"actions": [{"tool": PATROL, "args": {kn.PATROL_ARG: "кухня"}}]})
    assert trip_ask.targets(one) == ("кухня",)


@pytest.mark.parametrize("actions, unkept", [((ToolCall("get_robot_status", {}),), ("motion",)), ((ToolCall(PATROL, {}),), ()), ((), ("motion",))])
def test_a_promise_of_a_round_needs_the_round(actions, unkept):
    """Живая проба чата 01.01.2027: «Начинаю обход: проверю окна…» - а в команде один ``get_robot_status``."""
    said = "Начинаю обход: проверю окна, свет и пол во всех комнатах."
    assert unkept_done_claims(Command(speech=said, actions=actions)) == unkept
    assert done_claims("Еду в обход, тут тесно.") == (), "объезд препятствия"


# --- фразы ------------------------------------------------------------------------------------------------------------------


@pytest.mark.parametrize("args, items", [({}, "комнаты"), ({kn.PATROL_ARG: "кухня, зал"}, "кухня, зал")])
def test_words_of_a_step(args, items):
    chain = ac.chain_of([ToolCall(PATROL, args), ToolCall(TRIP, {"waypoint": "холл"})])
    assert ac.code_plan(chain).startswith(f"Обхожу: {items}.")
    assert done_claims(ac.code_plan(chain)) == ()
    assert ac.step_still(chain, 0) == "", "по комнатам робот ездит молча"
    assert ac.lone(ac.chain_of([ToolCall(PATROL, args)]))


TOLD = "Кухня: открыто окно, горит свет. Зал: окна закрыты, свет выключен."


def test_among_other_steps_the_robot_still_tells_what_it_found():
    """Живая модель на «обойди дом, потом вернись в холл» шлёт два шага: без слов тула звучало «Обошёл: комнаты.»."""
    chain = ac.chain_of([ToolCall(PATROL, {}), ToolCall(TRIP, {"waypoint": "холл"})])
    rooms, hall = chain.steps
    found = ac.StepOutcome(rooms, "done", result=SimpleNamespace(data={"summary": TOLD}))
    there = ac.StepOutcome(hall, "done")
    assert ac.step_news(chain, [found], 1).startswith(TOLD)
    assert ac.summary([found, there]) == f"Готово. Доехал: холл. {TOLD}"
    silent = ac.StepOutcome(rooms, "rejected", note="Руль занят.", result=SimpleNamespace(data={}))
    assert ac.summary([silent]) == "Не обошёл: комнаты. Руль занят."
    cut = ac.StepOutcome(rooms, "rejected", cut=True, result=SimpleNamespace(data={"summary": "Обход прервал."}))
    assert ac.summary([cut], stopped=True) == "Остановился. Не обошёл: комнаты."
    skipped = ac.StepOutcome(rooms, kn.CHAIN_STEP_SKIPPED)
    assert ac.summary([skipped], stopped=True) == "Остановился. Не стал: комнаты."


@pytest.mark.parametrize("outcome, said", [
    (("done", None, {"summary": TOLD}), TOLD),
    (("rejected", "camera_silent", {"summary": "Не пошёл в обход: камера молчит."}), "Не пошёл в обход: камера молчит."),
    (("rejected", "lock_held", {kn.NAV_OUTCOME_FIELD: "lock_held"}), phrases.text("motion.rejected.lock_held")),
])
def test_the_robot_promises_then_tells_what_the_tool_said(monkeypatch, outcome, said):
    """Отказ без слов тула (руль занят) - фразой класса."""
    monkeypatch.setattr(kn, "TRIP_START_WINDOW_S", 0.05)

    async def main():
        ports = Rooms([Answer(parse({"actions": [{"tool": PATROL, "args": {}}]}), "stub")])
        engine = engine_for(ports)
        await engine.run(Addressed("Робот, обойди дом", VOICE))
        assert await until(lambda: ports.going is not None)
        assert await until(lambda: any(kind == "say" for kind, _ in ports.log))
        ports.going.set_result(outcome)
        await settle(engine)
        return [text for kind, text in ports.log if kind == "say"]

    promise, told = asyncio.run(main())
    assert (promise, told) == ("Пошёл в обход.", said)


def test_every_phrase_is_in_the_catalog():
    catalog = phrases.catalog()
    verb = kn.CHAIN_VERBS[PATROL]
    assert {"patrol.started", verb.plan, verb.did, verb.missed} <= set(catalog)
    assert kn.TOOL_CLASSES[PATROL] == "action.motion" and PATROL in kn.LATE_SPOKEN_TOOLS
