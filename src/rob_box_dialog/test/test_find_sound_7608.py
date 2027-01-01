"""Поиск звука: «найди, где пищит», «поищи, где капает» (rob_box_project#7608) - слова, срез, вопрос «Поехать?» и фразы.

Тул робота ``find_sound`` прислушивается, отъезжает, прислушивается ещё и подъезжает к найденному; итог строит сам - ``summary``.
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
from rob_box_dialog.tools_view import asked_trip_tools, rides, sound_sought
from rob_box_dialog.turn import Answer, _Turn, offered_tools, settle, trip_view
from rob_box_dialog.words import done_claims
from stop_stand import Road, engine_for, until  # noqa: E402 - стенд рядом

HUNT, FIND, TRIP = kn.FIND_SOUND_TOOL, kn.FIND_TOOL, "navigate_to_waypoint"
ASKED = (
    "Робот, найди, где пищит", "поищи, где капает вода", "найди, что там гудит", "съезди найди, откуда этот гул", "найди источник шума",
    "можешь найти, где течёт?", "отыщи, что стучит", "поезжай и найди, где воет сигнализация", "найди, где льётся вода, и пришли фото",
    "поищи, где бежит вода", "найди, где лает собака", "найди, кто там плачет", "найди, что шипит", "подъедь туда, где пищит",
    "сходи посмотри, что там гремит", "Робот, поезжай на звук", "что за шум на кухне, съезди посмотри", "едь узнай, кто там стучит",
)
#: Ехать не велели, но, может, и придётся: тул в срезе, а поездка - вопросом «Поехать: …?».
MAYBE = ("разберись, что там пищит", "узнай, откуда гул", "проверь, где капает", "выясни, что шумит", "пищит что-то, посмотри")
OTHER = (
    "найди Максима", "где пищит?", "что там гудит?", "откуда звук?", "поищи в интернете рецепт борща", "у меня в ушах звенит",
    "найди мой рюкзак", "найди бутылку воды", "поехали гулять", "вылезай оттуда", "узнай, какая погода", "посмотри налево",
)


@pytest.fixture
def visible(monkeypatch):
    """Поиски у агента, как у робота: в каталоге пакета они скрыты (видимость - данные робота)."""
    for module in (tools_view, turn_module):
        tools_for = module.tools_for
        monkeypatch.setattr(
            module, "tools_for", lambda spec, owners=None, known=tools_for: (*known(spec, owners), HUNT, FIND)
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


@pytest.mark.parametrize("text", ASKED)
def test_a_sound_is_looked_for(visible, text):
    names = slice_of(text)
    assert sound_sought(text) and HUNT in names
    assert FIND not in names or names.index(HUNT) < names.index(FIND), "ищут не человека"
    assert HUNT in asked_trip_tools(text), "едет без вопроса «Поехать: …?»"
    assert rides(text), "отложенный поиск ждёт, пока отключат провод зарядки"


@pytest.mark.parametrize("text", MAYBE)
def test_it_may_have_to_go_and_asks_first(visible, text):
    assert HUNT in slice_of(text) and HUNT not in asked_trip_tools(text) and not rides(text)


@pytest.mark.parametrize("text", OTHER)
def test_other_searches_and_questions_stay_as_they_were(visible, text):
    assert not sound_sought(text) and HUNT not in slice_of(text)
    assert (FIND in slice_of(text)) == text.startswith(("найди", "поищи"))


@pytest.mark.parametrize("text, tool", [("найди песню про шум моря", "request_music"), ("найди звук сирены", "play_sound")])
def test_a_track_and_a_sound_effect_are_not_hunted(visible, text, tool):
    names = slice_of(text)
    assert names.index(tool) < (names + [HUNT]).index(HUNT) and not rides(text)


def test_an_unasked_search_is_offered():
    offered = parse({"actions": [{"tool": HUNT, "args": {kn.FIND_SOUND_ARG: "писк"}}]})
    assert trip_ask.targets(offered) == (kn.TRIP_ASK_SOUND,)
    assert trip_ask.question(offered).startswith("Поехать: искать звук?")


def test_words_of_a_step():
    chain = ac.chain_of([ToolCall(HUNT, {kn.FIND_SOUND_ARG: "писк"}), ToolCall(TRIP, {"waypoint": "холл"})])
    assert ac.code_plan(chain).startswith("Ищу: писк.")
    assert done_claims(ac.code_plan(chain)) == ()
    assert ac.step_still(chain, 0) == "", "пока прислушивается, робот молчит"
    assert ac.lone(ac.chain_of([ToolCall(HUNT, {})]))


TOLD = "Нашёл: писк - рядом холодильник, у точки «кухня»."


class Hunt(Road):
    """Поиск идёт, пока его не отпустят: ``going`` - ``(статус, причина, данные тула)``."""

    async def execute(self, actions, snapshot, turn_id):
        self.going = asyncio.get_running_loop().create_future()
        status, reason, data = await self.going
        return [self.result(actions[0], snapshot, turn_id, status, reason, data)]


@pytest.mark.parametrize("outcome, said", [
    (("done", None, {"summary": TOLD}), TOLD),
    (("rejected", "ear_off", {"summary": "Не поищу: слух сейчас выключен."}), "Не поищу: слух сейчас выключен."),
    (("rejected", "lock_held", {kn.NAV_OUTCOME_FIELD: "lock_held"}), phrases.text("motion.rejected.lock_held")),
])
def test_the_robot_promises_then_tells_what_the_tool_said(monkeypatch, outcome, said):
    """Отказ без слов тула (руль занят) - фразой класса."""
    monkeypatch.setattr(kn, "TRIP_START_WINDOW_S", 0.05)

    async def main():
        ports = Hunt([Answer(parse({"actions": [{"tool": HUNT, "args": {kn.FIND_SOUND_ARG: "писк"}}]}), "stub")])
        engine = engine_for(ports)
        await engine.run(Addressed("Робот, найди, где пищит", VOICE))
        assert await until(lambda: any(kind == "say" for kind, _ in ports.log))
        ports.going.set_result(outcome)
        await settle(engine)
        return [text for kind, text in ports.log if kind == "say"]

    assert asyncio.run(main()) == ["Пошёл искать, откуда звук.", said]


def test_among_other_steps_it_still_tells_where():
    chain = ac.chain_of([ToolCall(HUNT, {}), ToolCall(TRIP, {"waypoint": "холл"})])
    found = ac.StepOutcome(chain.steps[0], "done", result=SimpleNamespace(data={"summary": TOLD}))
    assert ac.summary([found, ac.StepOutcome(chain.steps[1], "done")]) == f"Готово. Доехал: холл. {TOLD}"
    lost = ac.StepOutcome(chain.steps[0], "rejected", note="Руль занят.", result=SimpleNamespace(data={}))
    assert ac.summary([lost]) == "Не нашёл: звук. Руль занят."


def test_a_photo_of_nothing_is_not_a_trip():
    """«Найди, где пищит, и пришли фото», а там тихо: сначала почему, потом чего не будет, - и не «Дальше не еду: снимок»."""
    quiet = "Прислушался и ничего отдельного не услышал: искать нечего."
    chain = ac.chain_of([ToolCall(TRIP, {"waypoint": "холл"}), ToolCall(HUNT, {}), ToolCall(kn.CAMERA_PHOTO_TOOL, {})])
    lost = ac.StepOutcome(chain.steps[1], "rejected", result=SimpleNamespace(data={"summary": quiet}))
    rest = ac.StepOutcome(chain.steps[2], kn.CHAIN_STEP_SKIPPED)
    assert ac.summary([ac.StepOutcome(chain.steps[0], "done"), lost, rest]) == f"Доехал: холл. {quiet} Не стал: снимок."


def test_what_it_is_looking_for_is_seen_on_the_way():
    trip = SimpleNamespace(tool=HUNT, args={kn.FIND_SOUND_ARG: "писк"})
    assert trip_view([trip]) == {"driving": True, "searching": "писк"}
    assert trip_view([SimpleNamespace(tool=HUNT, args={})]) == {"driving": True, "searching": "звук"}
