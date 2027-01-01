"""«Поезжай туда» - и рука (rob_box_project#7602): слова, срез, вопрос «Поехать?» и фразы.

Тул робота ``go_where_pointed`` смотрит на руку, говорит, на что показали, и едет; итог строит сам - ``summary``.
"""

import asyncio
from types import SimpleNamespace

import pytest

from rob_box_dialog import action_chain as ac
from rob_box_dialog import knowledge as kn
from rob_box_dialog import phrases, tools_view, trip_ask
from rob_box_dialog import turn as turn_module
from rob_box_dialog.address import VOICE, Addressed
from rob_box_dialog.command import ToolCall, parse
from rob_box_dialog.deadline import TurnDeadline
from rob_box_dialog.owners import OWNERS
from rob_box_dialog.session import Session
from rob_box_dialog.tools_view import asked_trip_tools, pointed_named, rides
from rob_box_dialog.turn import Answer, _Turn, offered_tools, settle
from rob_box_dialog.words import done_claims
from stop_stand import Road, engine_for, until  # noqa: E402 - стенд рядом

THERE, TRIP = kn.POINTED_TOOL, "navigate_to_waypoint"
SHOWN = (
    "Робот, поезжай туда", "езжай вон туда", "подъедь вон к тому", "робот, встань вон там", "давай, едь в ту сторону",
    "поезжай туда, куда я показываю", "подъезжай, куда покажу рукой", "можешь съездить туда?",
)
TOLD = (
    "поезжай на кухню", "поезжай туда, где пахнет", "съезди туда и обратно", "поезжай туда же", "вернись обратно", "вон там сидит кошка",
    "кто там?", "покажу тебе фокус", "туда не надо", "встань на зарядку", "встань ровно",
)


@pytest.fixture
def visible(monkeypatch):
    """Тул у агента, как у робота: в каталоге пакета он скрыт (видимость - данные робота)."""
    for module in (tools_view, turn_module):
        tools_for = module.tools_for
        monkeypatch.setattr(module, "tools_for", lambda spec, owners=None, known=tools_for: (*known(spec, owners), THERE))


def slice_of(text):
    """Тулы хода сверх всегда-видимых, по порядку."""
    ports = SimpleNamespace(map_items=lambda: None, trips_in_flight=lambda: ())
    session = Session("personality", owners=OWNERS)
    engine = SimpleNamespace(session=session, _ports=ports, chains={})
    offered = offered_tools(engine, _Turn("t1", 0, text, VOICE, TurnDeadline(60.0)), session.snapshot, ())
    names = [tool.name for tool in offered]
    assert len(names) <= kn.TOOLS_VISIBLE_MAX and len(set(names)) == len(names)
    return [name for name in names if name not in kn.TOOLS_ALWAYS]


@pytest.mark.parametrize("text", SHOWN)
def test_the_place_is_shown_and_not_named(visible, text):
    names = slice_of(text)
    assert pointed_named(text) and names[0] == THERE, "первым: место не назвали"
    assert TRIP in names, "«туда» бывает и о месте из разговора - решает модель"
    assert THERE in asked_trip_tools(text), "едет без вопроса «Поехать: …?»"
    assert rides(text), "отложенная поездка ждёт, пока отключат провод зарядки"


@pytest.mark.parametrize("text", TOLD)
def test_the_named_place_needs_no_hand(visible, text):
    assert not pointed_named(text) and THERE not in slice_of(text)


def test_an_unasked_trip_is_offered():
    offered = parse({"actions": [{"tool": THERE, "args": {}}]})
    assert trip_ask.targets(offered) == (kn.TRIP_ASK_POINTED,)
    assert trip_ask.question(offered).startswith("Поехать: туда, куда показываешь?")


def test_words_of_a_step():
    chain = ac.chain_of([ToolCall(THERE, {}), ToolCall(TRIP, {"waypoint": "холл"})])
    assert ac.code_plan(chain).startswith("Еду: куда показали.") and done_claims(ac.code_plan(chain)) == ()
    went = ac.StepOutcome(chain.steps[0], "done", result=SimpleNamespace(data={"summary": "Подъехал к предмету «диван»."}))
    assert ac.summary([went, ac.StepOutcome(chain.steps[1], "done")]) == "Готово. Доехал: холл. Подъехал к предмету «диван»."
    lost = ac.StepOutcome(chain.steps[0], "rejected", note="Руль занят.", result=SimpleNamespace(data={}))
    assert ac.summary([lost]) == "Не доехал: куда показали. Руль занят."


class Ride(Road):
    """Поездка идёт, пока её не отпустят: ``going`` - ``(статус, причина, данные тула)``."""

    async def execute(self, actions, snapshot, turn_id):
        self.going = asyncio.get_running_loop().create_future()
        status, reason, data = await self.going
        return [self.result(actions[0], snapshot, turn_id, status, reason, data)]


NO_HAND = "Не понял, куда ты показываешь. Покажи прямой рукой - или назови место."


@pytest.mark.parametrize("outcome, said", [
    (("done", None, {"summary": "Подъехал к предмету «диван»."}), "Подъехал к предмету «диван»."),
    (("rejected", "no_hand", {"summary": NO_HAND}), NO_HAND),
    (("rejected", "lock_held", {kn.NAV_OUTCOME_FIELD: "lock_held"}), phrases.text("motion.rejected.lock_held")),
])
def test_the_robot_looks_then_tells_what_the_tool_said(monkeypatch, outcome, said):
    """Отказ без слов тула (руль занят) - фразой класса."""
    monkeypatch.setattr(kn, "TRIP_START_WINDOW_S", 0.05)

    async def main():
        ports = Ride([Answer(parse({"actions": [{"tool": THERE, "args": {}}]}), "stub")])
        engine = engine_for(ports)
        await engine.run(Addressed("Робот, поезжай туда", VOICE))
        assert await until(lambda: any(kind == "say" for kind, _ in ports.log))
        ports.going.set_result(outcome)
        await settle(engine)
        return [text for kind, text in ports.log if kind == "say"]

    assert asyncio.run(main()) == ["Смотрю, куда показываешь.", said]
