"""«Посмотри туда» - и рука (rob_box_project#7602): слова, срез, фраза ожидания, поручение и вереница.

Тул робота ``look_where_pointed`` смотрит на руку и поворачивается туда же; на что показали, говорит сам - ``summary`` и ``target``.
"""

import asyncio
from dataclasses import replace
from types import SimpleNamespace

import pytest

from rob_box_dialog import action_chain as ac
from rob_box_dialog import knowledge as kn
from rob_box_dialog import phrases, tools_view
from rob_box_dialog import turn as turn_module
from rob_box_dialog.address import VOICE, Addressed
from rob_box_dialog.command import Command, ToolCall, parse, validate
from rob_box_dialog.deadline import TurnDeadline
from rob_box_dialog.owners import OWNERS, owner_of
from rob_box_dialog.respond import ActionResult
from rob_box_dialog.session import Session
from rob_box_dialog.tools_view import (asked_trip_tools, look_errand, look_pointed_named, motion_named, motion_refusal,
                                       pointed_named)
from rob_box_dialog.turn import (Answer, _Turn, looked_for_something, offered_tools, outcome_phrase, settle, shown_place,
                                 stop_note)
from rob_box_dialog.words import done_claims
from stop_stand import Ports, engine_for, trip  # noqa: E402 - стенд рядом

LOOK, THERE = kn.LOOK_POINTED_TOOL, kn.POINTED_TOOL
SHOWN = (
    "Робот, посмотри туда", "глянь вон туда", "а вон там что?", "что это вон там такое?", "кто это вон там сидит?",
    "сфотографируй вон то", "сфоткай-ка вон ту штуку", "прочитай, что вон там написано", "что написано вон на той табличке?",
    "повернись туда", "развернись вон в ту сторону", "посмотри, куда я показываю", "посмотри в ту сторону", "видишь вон ту коробку?",
    "сними на камеру вон того кота", "можешь посмотреть туда?",
)
TOLD = (
    "посмотри налево", "посмотри на меня", "что там на кухне?", "посмотри, что там на кухне", "что там по погоде?", "кто там?",
    "вон там сидит кошка", "посмотри туда, где окно", "сфотографируй меня", "что я тебе показываю?", "повернись ко мне",
    "смотри, он пошёл вон", "видишь, там никого", "покажи победу", "глянь, кого выгнали вон из комнаты",
)
RIDES = ("поезжай туда", "подъедь вон к тому и сфотографируй", "съезди туда и посмотри, что там", "встань вон там")


@pytest.fixture
def visible(monkeypatch):
    """Тулы у агента, как у робота: в каталоге пакета они скрыты (видимость - данные робота)."""
    for module in (tools_view, turn_module):
        tools_for = module.tools_for
        monkeypatch.setattr(module, "tools_for",
                            lambda spec, owners=None, known=tools_for: (*known(spec, owners), LOOK, THERE))


def slice_of(text):
    """Тулы хода сверх всегда-видимых, по порядку."""
    ports = SimpleNamespace(map_items=lambda: None, trips_in_flight=lambda: ())
    session = Session("personality", owners=OWNERS)
    engine = SimpleNamespace(session=session, _ports=ports, chains={})
    offered = offered_tools(engine, _Turn("t1", 0, text, VOICE, TurnDeadline(60.0)), session.snapshot, ())
    names = [tool.name for tool in offered]
    assert len(names) <= kn.TOOLS_VISIBLE_MAX and len(set(names)) == len(names)
    return [name for name in names if name not in kn.TOOLS_ALWAYS]


def test_it_is_a_turn_in_place():
    assert kn.TOOL_CLASSES[LOOK] == "action.motion" and owner_of(LOOK) == "navigation"
    assert LOOK in kn.MOTION_TOOLS and LOOK in kn.CHAIN_TRIP_TOOLS, "у него бывает поручение"
    assert LOOK in kn.TURN_IN_PLACE_TOOLS and ac.turns_in_place(ToolCall(LOOK, {}))
    assert LOOK not in kn.TRIP_ASK_TOOLS and LOOK not in kn.LATE_SPOKEN_TOOLS, "не поездка: «Поехать?» не спрашивает, ход его ждёт"


@pytest.mark.parametrize("text", SHOWN)
def test_the_place_to_look_at_is_shown(visible, text):
    names = slice_of(text)
    assert look_pointed_named(text) and names[0] == LOOK and THERE not in names, "смотреть - не ехать"
    assert LOOK in asked_trip_tools(text) and motion_refusal(LOOK, text) is None
    assert motion_named(text) or motion_refusal("navigate_to_waypoint", text), "а ехать так не просят"


@pytest.mark.parametrize("text", TOLD + RIDES)
def test_nothing_to_look_at(visible, text):
    assert not look_pointed_named(text) and LOOK not in slice_of(text)


@pytest.mark.parametrize("text", RIDES)
def test_a_ride_is_a_ride(visible, text):
    assert pointed_named(text) and slice_of(text)[0] == THERE


def test_unasked_look_is_refused():
    assert motion_refusal(LOOK, "расскажи анекдот") == phrases.text("motion.rejected.not_asked")


@pytest.mark.parametrize("text, tool", [
    ("сфотографируй вон то", kn.CAMERA_PHOTO_TOOL), ("прочитай, что вон там написано", kn.READ_TEXT_TOOL)])
def test_the_errand_has_its_own_tool_beside(visible, monkeypatch, text, tool):
    """Снять и прочитать модель может и следом за взглядом, и поручением: оба тула в срезе."""
    for module in (tools_view, turn_module):
        tools_for = module.tools_for
        monkeypatch.setattr(module, "tools_for",
                            lambda spec, owners=None, known=tools_for: (*known(spec, owners), tool))
    assert tool in slice_of(text)


def outcome(status="done", **data):
    return ActionResult("t1/0", 0, "personality", LOOK, "action.motion", status, None, data)


def test_what_is_there_is_told_by_the_tool():
    assert outcome_phrase([outcome(summary="Там диван.", target="диван")]) == "Там диван."
    tight = "Не повернулся: тесно, в развороте препятствие."
    assert outcome_phrase([outcome("rejected", summary=tight, blocked=True)]) == tight


def test_the_person_hears_at_once_that_the_hand_is_looked_at():
    """Он стоит с вытянутой рукой: шесть секунд молчания - и рука опустится."""
    assert kn.PROGRESS_TOOL_AFTER_S[LOOK] < 1.0
    key = kn.PROGRESS_TOOL_PHRASES[LOOK]
    assert "куда показываешь" in phrases.text(key) and key != kn.PROGRESS_PHRASES["action.motion"]


def step(then=None, **data):
    chain = ac.chain_of([ToolCall(LOOK, {}, then=then)])
    return ac.StepOutcome(chain.steps[0], "done", result=SimpleNamespace(data=data))


def test_the_errand_knows_what_was_shown():
    """«Что это вон там?» - поручение видит, на что показали, и что робот никуда не приехал."""
    seen = step("скажи, что там", target="диван")
    assert shown_place(seen) == "диван"
    assert stop_note(seen.step, "диван") == "[смотришь туда, куда показал человек: диван. Поручение себе: скажи, что там]"
    assert "место без имени" in stop_note(seen.step, shown_place(step("скажи, что там")))
    away = ac.chain_of([ToolCall("navigate_to_waypoint", {"waypoint": "холл"}, then="поздоровайся")]).steps[0]
    assert shown_place(ac.StepOutcome(away, "done", result=SimpleNamespace(data={"target": "диван"}))) == ""
    assert stop_note(away) == "[приехал: холл. Поручение себе по приезде: поздоровайся]"


def test_words_of_a_step():
    chain = ac.chain_of([ToolCall(LOOK, {}, then="сфотографируй")])
    assert ac.code_plan(chain) == "Посмотрю, куда показали." and done_claims(ac.code_plan(chain)) == ()
    assert ac.summary([step(summary="Там диван.")]) == "Готово. Там диван."
    lost = ac.StepOutcome(chain.steps[0], "rejected", note="Руль занят.", result=SimpleNamespace(data={}))
    assert ac.summary([lost]) == "Не посмотрел, куда показали. Руль занят." and ac.near_miss(lost), "и маршрут едет дальше"


def test_look_and_do_runs_as_a_chain(visible, monkeypatch):
    """«Сфотографируй вон то»: повернулся - и ход с поручением, в котором видно, на что показали."""
    cmd = parse({"actions": [{"tool": LOOK, "args": {}, kn.STOP_BRIEF_FIELD: "скажи, что там"}]})
    checked = validate(cmd, [LOOK, "navigate_to_waypoint"])
    assert isinstance(checked, Command) and ac.runs_as_chain(checked.actions), checked
    ports = looked(monkeypatch, "Робот, что это вон там?", cmd, parse({"speech": "Там диван, а на нём кот."}))
    assert ("say", "Там диван, а на нём кот.") in ports.log, ports.log


def looked(monkeypatch, text, *answers):
    """Просьба и рука: что робот сделал и сказал по порядку, пока модель отвечала ``answers``."""
    for name in ("STOP_SPEECH_POLL_S", "STOP_REPLY_WINDOW_S", "STOP_REPLY_WINDOW_AFTER_WORDS_S", "STOP_REPLY_STT_LAG_S",
                 "LOOK_SETTLE_S"):
        monkeypatch.setattr(kn, name, 0.0)

    class Seeing(Ports):
        async def execute(self, actions, snapshot, turn_id):
            results = await super().execute(actions, snapshot, turn_id)
            shown = {"summary": "Там диван.", "target": "диван"}
            return [replace(one, data={**one.data, **shown}) if one.tool == LOOK else one for one in results]

    async def main():
        ports = Seeing([Answer(answer, "stub") for answer in answers])
        engine = engine_for(ports)
        await engine.run(Addressed(text, VOICE))
        await settle(engine)
        return ports

    return asyncio.run(main())


@pytest.mark.parametrize("text, errand, sees", [
    ("Робот, что это вон там?", kn.LOOK_ERRAND_TELL, True), ("Робот, прочитай, что вон там написано", kn.LOOK_ERRAND_READ, True),
    ("Робот, сфотографируй вон то", kn.LOOK_ERRAND_PHOTO, False)])
def test_the_forgotten_errand_is_given_by_the_code(visible, monkeypatch, text, errand, sees):
    """Модель позвала один взгляд. Код помнит, зачем, и рассказ - по тому, что видно сейчас: на пробе модель два раза из пяти сказала
    «больше ничего не вижу», не взглянув. Снимку этот взгляд не нужен."""
    ports = looked(monkeypatch, text, parse({"actions": [{"tool": LOOK, "args": {}}]}), parse({"speech": "Вот."}))
    done = [row for row in ports.log if row[0] in ("go", "look")]
    assert done == [("go", LOOK), *[("look", "get_perception_context")] * sees], ports.log
    asked = [words for kind, words in ports.log if kind == "ask"]
    assert errand in asked[1] and "диван" in asked[1] and ("say", "Вот.") in ports.log


def test_just_look_there(visible, monkeypatch):
    """«Посмотри вон туда»: повернулся, назвал, что там знает, - и всё."""
    ports = looked(monkeypatch, "Робот, посмотри вон туда", parse({"actions": [{"tool": LOOK, "args": {}}]}))
    assert [row for row in ports.log if row[0] != "ask"] == [("go", LOOK), ("say", "Там диван.")], ports.log


@pytest.mark.parametrize("text, errand", [
    ("Робот, сфотографируй вон то", kn.LOOK_ERRAND_PHOTO), ("сфоткай-ка вон ту штуку", kn.LOOK_ERRAND_PHOTO),
    ("сними на камеру вон того кота", kn.LOOK_ERRAND_PHOTO), ("прочитай, что вон там написано", kn.LOOK_ERRAND_READ),
    ("что написано вон на той табличке?", kn.LOOK_ERRAND_READ), ("что это вон там такое?", kn.LOOK_ERRAND_TELL),
    ("посмотри туда, что там", kn.LOOK_ERRAND_TELL), ("видишь вон ту коробку?", kn.LOOK_ERRAND_TELL),
    ("Робот, посмотри туда", ""), ("повернись туда", ""), ("посмотри в ту сторону", ""),
])
def test_what_to_do_there_is_in_the_words_of_the_person(text, errand):
    """Живая проба 01.01.2027, «сфотографируй вон то»: пять раз из шести модель звала один взгляд, и снимка не было."""
    turn = _Turn("t1", 0, text, VOICE, TurnDeadline(60.0))
    assert look_errand(text) == errand
    command = Command(actions=(ToolCall(LOOK, {}),))
    assert looked_for_something(turn, command, (LOOK,)).actions == (ToolCall(LOOK, {}, then=errand or None),)
    assert looked_for_something(turn, command, ("navigate_to_waypoint",)) is command, "у продукта такого тула нет"


@pytest.mark.parametrize("tool", [kn.CAMERA_PHOTO_TOOL, "read_text", "get_perception_context"])
def test_first_turn_there_then_do_it(tool):
    """Ещё раз из шести модель сняла то, что прямо перед роботом, а не то, на что показали."""
    turn = _Turn("t1", 0, "Робот, сфотографируй вон то", VOICE, TurnDeadline(60.0))
    command = Command(actions=(ToolCall(tool, {"people": False}),), speech="Снимаю.")
    assert looked_for_something(turn, command, (LOOK,)).actions == (ToolCall(LOOK, {}, then=kn.LOOK_ERRAND_PHOTO),)
    turn.acted = (ToolCall(LOOK, {}),)
    assert looked_for_something(turn, command, (LOOK,)) is command, "уже повернулся"


@pytest.mark.parametrize("text, command", [
    ("сфотографируй вон то", Command(actions=(ToolCall(LOOK, {}, then="сфотографируй кота"),))),
    ("сфотографируй вон то", Command(actions=(ToolCall(LOOK, {}), ToolCall(kn.CAMERA_PHOTO_TOOL, {})))),
    ("сфотографируй вон то", Command(actions=(ToolCall(THERE, {}),))),
    ("сфотографируй вон то", Command(speech="Не вижу.")),
    ("сфотографируй меня", Command(actions=(ToolCall(kn.CAMERA_PHOTO_TOOL, {}),))),
    ("прочитай табличку", Command(actions=(ToolCall("read_text", {}),))),
], ids=["поручено", "снимает сама", "поездка", "без дела", "человека", "то, что прямо"])
def test_the_model_that_has_decided_is_left_alone(text, command):
    turn = _Turn("t1", 0, f"Робот, {text}", VOICE, TurnDeadline(60.0))
    assert looked_for_something(turn, command, (LOOK,)) is command


def test_a_note_of_the_code_is_not_a_request():
    """Ход с поручением: его слова - не просьба человека, второго взгляда с тем же поручением нет."""
    turn = _Turn("t1", 0, "[смотришь туда, куда показал человек: диван. Поручение себе: сфотографируй]", kn.STOP_SOURCE,
                 TurnDeadline(60.0))
    command = Command(actions=(ToolCall(kn.CAMERA_PHOTO_TOOL, {}),))
    assert looked_for_something(turn, command, (LOOK,)) is command


def test_a_look_beside_a_trip_is_not_a_place():
    """«Съезди в холл и посмотри вон туда»: место остановки - холл, план называет только поездку."""
    chain = ac.chain_of(parse({"actions": [trip("холл"), {"tool": LOOK, "args": {}}]}).actions)
    assert turn_module.stop_place(chain, 1) == "холл" and ac.code_plan(chain) == "Еду: холл."
