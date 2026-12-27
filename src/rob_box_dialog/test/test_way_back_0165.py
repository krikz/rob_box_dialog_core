"""«Съезди в холл и вернись сюда», «вернись обратно»: робот помнит, откуда его послали (``way_back``, ADR-0165 §9.6).

Живая модель на сухом стенде 27.12.2026: «съезди в холл и вернись сюда» - 11 ответов из 12 кончались в столовой, на кухне или
в аудитории; «вернись обратно» - девять в холле. Точки «здесь» на карте не было, и модель выбирала место наугад.
"""

import asyncio

import pytest

from rob_box_dialog import knowledge as kn
from rob_box_dialog import stop_notes
from rob_box_dialog import way_back as wb
from rob_box_dialog.address import SOURCE_TELEGRAM, VOICE, Addressed
from rob_box_dialog.chats import ChatPorts
from rob_box_dialog.command import Command, Form, ToolCall, parse, validate
from rob_box_dialog.execute import ActionRequest, owner_event, sent
from rob_box_dialog.respond import ActionResult, phrase_from_result
from rob_box_dialog.session import Session
from rob_box_dialog.turn import Answer, settle
from stop_stand import Ports, engine_for, trip, words  # noqa: E402 — стенд рядом

MAP = ("столовая", "аудитория 101", "холл", "кухня")
WAY = {"столовая": (6.0, -2.4, 0.0), "аудитория 101": (12.0, 1.0, 0.0), "холл": (0.2, 0.0, 0.0), "кухня": (3.0, 4.0, 0.0)}
HERE, BACK = (4.5, 1.5, 0.7), kn.BACK_PLACE


def go(*places):
    return Answer(parse({"speech": "Еду.", "actions": [trip(place) if isinstance(place, str) else trip(*place) for place in places]}),
                  "stub")


class Road(Ports):
    """Робот на карте: приехал - стоит там. ``drove`` - имя места и координаты, с которыми поездка ушла владельцу."""

    def __init__(self, answers, at=HERE, known=MAP, **kwargs):
        super().__init__(answers, **kwargs)
        self.at, self.known, self.drove, self.map = at, known, [], "этаж"
        self.way_back = wb.WayBack(lambda: self.at, lambda: self.map)

    def waypoints(self):
        return self.known

    async def execute(self, actions, snapshot, turn_id):
        out = await super().execute(actions, snapshot, turn_id)
        for call, result in zip(actions, out):
            if call.tool == kn.TRIP_OFFER_TOOL and result.status == "done":
                self.drove.append((call.args["waypoint"], call.spot))
                self.at = call.spot or WAY.get(call.args["waypoint"], self.at)
        return out


def hear(ports, *lines, session=None):
    """Реплики одна за другой: каждая - когда робот доехал после прошлой."""
    async def main():
        engine = engine_for(ports, session or Session("personality"))
        for line in lines:
            await engine.run(line if isinstance(line, Addressed) else Addressed(line, VOICE))
            await settle(engine)

    asyncio.run(main())
    return ports


# -- где эта точка ----------------------------------------------------------------------------------------------------


def test_after_other_places_it_is_where_the_robot_was_sent_from():
    ports = hear(Road([go("холл", BACK)]), "Робот, съезди в холл и вернись сюда")
    assert ports.drove == [("холл", None), (BACK, HERE)]


def test_first_in_the_command_it_is_where_the_robot_came_from():
    ports = hear(Road([go("холл"), go(BACK)]), "Робот, поезжай в холл", "Робот, вернись обратно")
    assert ports.drove == [("холл", None), (BACK, HERE)]


def test_back_and_back_again_swaps_the_two_places():
    ports = hear(Road([go("холл"), go(BACK), go(BACK)]), "Робот, поезжай в холл", "Робот, вернись обратно", "Робот, вернись обратно")
    assert [spot for _, spot in ports.drove] == [None, HERE, WAY["холл"]]


def test_the_robot_that_has_not_moved_is_already_there():
    assert hear(Road([go(BACK)]), "Робот, вернись обратно").drove == [(BACK, HERE)]


def test_guests_are_led_back_to_where_they_came_from():
    lead = parse({"speech": "Идём обратно.", "actions": [
        {"tool": kn.FACE_GROUP_TOOL, "args": {}}, {"tool": kn.APPROACH_TOOL, "args": {}}, trip(BACK)]})
    ports = hear(Road([go("холл"), Answer(lead, "stub")]), "Робот, поезжай в холл", "Робот, проведи гостей обратно")
    assert ports.drove[-1] == (BACK, HERE), "разворот и подъезд к гостям - ещё не дорога"


def test_the_report_goes_to_the_one_who_asked():
    ports = hear(Road([go(("кухня", "глянь, кто здесь"), (BACK, "доложи, кто на кухне")), words("Никого."), words("На кухне никого.")]),
                 "Робот, съезди на кухню, посмотри, кто там, и доложи мне")
    assert ports.drove == [("кухня", None), (BACK, HERE)]


def test_another_map_and_the_place_is_forgotten():
    ports = Road([go("холл"), go(BACK)], outcome={BACK: ("rejected", kn.NAV_UNKNOWN_TARGET)})

    async def main():
        engine = engine_for(ports, Session("personality"))
        await engine.run(Addressed("Робот, поезжай в холл", VOICE))
        await settle(engine)
        ports.map = "двор"
        assert ports.way_back.leave(False) == (None, None), "координаты прошлой карты ничего не значат"

    asyncio.run(main())


def test_the_place_is_new_only_when_a_person_sends_the_standing_robot():
    at = [HERE]
    back = wb.WayBack(lambda: at[0])
    assert back.leave(True) == (HERE, HERE)
    at[0] = WAY["холл"]
    assert back.leave(False) == (HERE, HERE), "в пути, на продолжении просьбы - прежнее"
    assert back.leave(True) == (HERE, WAY["холл"])
    at[0] = None
    assert back.known() and back.leave(True) == (WAY["холл"], None), "где стоит, не знает - и обмана нет"


def test_the_middle_of_the_road_is_not_a_place_to_return_to():
    """Робота послали голосом, а чат шлёт его дальше: поездок голоса ход чата не видит, их видит хост (``moving``)."""
    at, moving = [HERE], [False]
    back = wb.WayBack(lambda: at[0], moving=lambda: moving[0])
    back.leave(True)
    at[0], moving[0] = (5.0, 0.4, 0.0), True
    assert back.leave(True) == (HERE, HERE)


# -- чего ждать от модели ---------------------------------------------------------------------------------------------


@pytest.mark.parametrize("text, told", [
    ("Робот, съезди в холл и вернись сюда", True), ("Робот, вернись обратно", True), ("Робот, езжай домой", True),
    ("Робот, съезди на кухню, посмотри, кто там, и доложи мне", True), ("Робот, привези чай с кухни", True),
    ("Робот, покажи гостям столовую и холл", True), ("Робот, поезжай на старт", True),
    ("Робот, поезжай в холл", False), ("Робот, объедь все комнаты", False), ("Робот, расскажи анекдот", False),
])
def test_the_model_is_told_about_the_place(text, told):
    ports = hear(Road([words("Хорошо.")]), text)
    assert (kn.MAP_BACK_NOTE in ports.asked[0][0][-1]["content"]) is told


def test_a_host_without_the_pose_has_no_such_place():
    ports = Road([words("Хорошо.")])
    ports.way_back = None
    note = hear(ports, "Робот, съезди в холл и вернись сюда").asked[0][0][-1]["content"]
    assert "точки карты" in note and kn.MAP_BACK_NOTE not in note


def test_a_point_of_the_map_with_this_name_is_an_ordinary_point():
    ports = hear(Road([go(BACK)], known=(*MAP, BACK)), "Робот, поезжай на точку старта")
    assert kn.MAP_BACK_NOTE not in ports.asked[0][0][-1]["content"]


@pytest.mark.parametrize("back, wrong", [(BACK, []), ("", [kn.VIOLATION_UNKNOWN_WAYPOINT])])
def test_the_form_lets_the_robot_go_there(back, wrong):
    result = validate(parse({"actions": [trip("точку старта")]}), [kn.TRIP_OFFER_TOOL], form=Form(waypoints=MAP, back=back))
    assert ([] if isinstance(result, Command) else [violation.reason for violation in result.all]) == wrong


def test_at_a_stop_only_the_places_of_the_route():
    ports = hear(Road([go(("столовая", "спроси, как дела"), "холл"), words("Как дела?"), words("Понял.")]),
                 "Робот, объедь столовую и холл, спроси, как дела")
    assert ports.drove[0][0] == "столовая"
    assert kn.MAP_BACK_NOTE not in "".join(entry[0][-1]["content"] for entry in ports.asked[1:])


# -- владелец и фразы -------------------------------------------------------------------------------------------------


def request(spot):
    return ActionRequest("t1", 0, "personality", kn.TRIP_OFFER_TOOL, {"waypoint": BACK}, "action.motion", 3.0, spot=spot)


def test_the_owner_gets_the_coordinates_and_the_phrase_gets_the_name():
    assert sent(request(HERE)) == ("navigate_to_coordinates", {"x": 4.5, "y": 1.5, "theta": 0.7})
    assert sent(request(None)) == (kn.TRIP_OFFER_TOOL, {"waypoint": BACK})
    event = owner_event(request(HERE), type("Result", (), {"data": {"target": "(4.5, 1.5)", "arrival": kn.NAV_ARRIVED}})())
    assert (event.status, event.data["target"]) == ("done", BACK)


@pytest.mark.parametrize("status, data, said", [
    ("pending", {}, "Еду к точке старта."), ("done", {"arrival": kn.NAV_ARRIVED}, "Приехал на точку старта."),
    ("done", {"arrival": kn.NAV_ALREADY_THERE}, "Я уже на точке старта."),
    ("rejected", {"outcome": kn.NAV_UNKNOWN_TARGET}, "Не знаю точку старта."),
])
def test_the_phrases_name_the_place(status, data, said):
    target = {} if status == "pending" else {"target": BACK}
    result = ActionResult("t1", 0, "personality", kn.TRIP_OFFER_TOOL, "action.motion", status, None, {"waypoint": BACK, **target, **data})
    assert phrase_from_result(result).text == said


def test_the_note_of_the_route_does_not_remember_this_place():
    notes = stop_notes.heard(stop_notes.opened(BACK, 0), "Спасибо, понял")
    assert stop_notes.record(notes, "доложи, кто на кухне", None, 0) == ""
    assert stop_notes.record(stop_notes.heard(stop_notes.opened("кухня", 0), "Спасибо"), "доложи", None, 0)


# -- чат --------------------------------------------------------------------------------------------------------------


def test_the_chat_shares_the_place_and_the_map_with_the_voice():
    back = wb.WayBack(lambda: HERE)
    ports = ChatPorts(type("Base", (), {"way_back": back, "waypoints": lambda self: MAP})(), 1, lambda *args, **kwargs: None)
    assert ports.way_back is back and ports.waypoints() == MAP
    bare = ChatPorts(object(), 1, lambda *args, **kwargs: None)
    assert (bare.way_back, bare.waypoints()) == (None, None)


def test_the_robot_returns_when_asked_in_the_chat_too():
    ports = Road([go("холл"), go(BACK)])
    session = Session(kn.TEXT_CHANNEL_AGENT)
    hear(ports, Addressed("съезди в холл", SOURCE_TELEGRAM), Addressed("вернись обратно", SOURCE_TELEGRAM), session=session)
    assert ports.drove == [("холл", None), (BACK, HERE)]


@pytest.mark.parametrize("call, back, away", [
    (ToolCall(kn.TRIP_OFFER_TOOL, {"waypoint": "на точку старта"}), True, True),
    (ToolCall(kn.TRIP_OFFER_TOOL, {"waypoint": "холл"}), False, True),
    (ToolCall(kn.APPROACH_TOOL, {}), False, False), (ToolCall(kn.APPROACH_TOOL, {"name": "Маша"}), False, True),
    (ToolCall(kn.FACE_GROUP_TOOL, {}), False, False), (ToolCall("play_sound", {"name": "beep"}), False, False),
])
def test_what_takes_the_robot_away(call, back, away):
    assert (wb.is_back(call), wb.leaves(call)) == (back, away)

