"""Просили провести по местам, а команда - один разворот к гостям: не ответ (``command._check_places_due``).

Живая модель на сухом стенде 27.12.2026, просьбы об экскурсии: 4 команды из 72 - только ``face_group``; робот говорил «Повернулся к
вам.» и никуда не ехал.
"""

import asyncio

import pytest

from rob_box_dialog import knowledge as kn
from rob_box_dialog.address import VOICE, Addressed
from rob_box_dialog.command import HINTS, Command, Form, current_form, parse, validate
from rob_box_dialog.session import Session
from rob_box_dialog.turn import settle
from stop_stand import Ports, engine_for, trip, words  # noqa: E402 — стенд рядом

TOOLS = ["navigate_to_waypoint", "list_waypoints", "get_perception_context", kn.FACE_GROUP_TOOL, kn.APPROACH_TOOL, *kn.INAUDIBLE_TOOLS]
MAP = ("столовая", "аудитория 101", "холл")
TURN = {"tool": kn.FACE_GROUP_TOOL, "args": {}}


def reasons(actions, due=("столовая",)):
    result = validate(parse({"speech": "Идём!", "actions": actions}), TOOLS, form=Form(places_due=due))
    return [] if isinstance(result, Command) else [violation.reason for violation in result.all]


@pytest.mark.parametrize("actions, wrong", [
    ([TURN], True), ([{"tool": kn.APPROACH_TOOL, "args": {}}], True), ([TURN, {"tool": kn.APPROACH_TOOL, "args": {}}], True),
    ([TURN, trip("столовая")], False), ([trip("столовая")], False), ([{"tool": "get_perception_context", "args": {}}], False), ([], False),
])
def test_a_turn_alone_is_not_a_route(actions, wrong):
    assert (kn.VIOLATION_PLACES_DUE in reasons(actions)) is wrong
    assert kn.VIOLATION_PLACES_DUE not in reasons(actions, due=())


def due(text, known=MAP):
    """Места, куда велено ехать, в форме хода."""
    forms = []

    class Seen(Ports):
        def waypoints(self):
            return known

        async def ask(self, messages, tools, timeout_s):
            forms.append(current_form())
            return await super().ask(messages, tools, timeout_s)

    async def main():
        engine = engine_for(Seen([words("Хорошо.")]), Session("personality"))
        await engine.run(Addressed(text, VOICE))
        await settle(engine)

    asyncio.run(main())
    return forms[0].places_due


@pytest.mark.parametrize("text, places", [
    ("Робот, проведи гостей в столовую и в холл", ("столовая", "холл")), ("Робот, проведи гостей по этажу", MAP),
    ("Робот, повернись ко мне", ()), ("Робот, что в столовой на обед?", ()), ("Робот, поезжай на базу", ()),
])
def test_places_are_due_when_told_to_go_there(text, places):
    assert due(text) == places


def test_hint_asks_for_the_whole_route():
    assert "одной командой" in HINTS[kn.VIOLATION_PLACES_DUE]
