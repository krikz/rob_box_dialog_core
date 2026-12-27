"""Точки карты в просьбе ехать: модель знает их сразу и не спрашивает тулом (``turn.places_note``).

Живая модель на сухом стенде 27.12.2026, по 24 ответа: «поезжай в холл» - 8 раз сперва ``list_waypoints``, объезд трёх мест -
15, «покажи гостям столовую, аудиторию сто один, холл и кухню» - 22: лишний вызов и полторы секунды до «Еду».
"""

import asyncio

import pytest

from rob_box_dialog import knowledge as kn
from rob_box_dialog.address import SOURCE_TELEGRAM, STOP_REPLY, VOICE, Addressed
from rob_box_dialog.session import Session
from rob_box_dialog.turn import settle
from stop_stand import Ports, engine_for, words  # noqa: E402 — стенд рядом

MAP = ("столовая", "аудитория 101", "холл", "кухня")


def asked(text, source=VOICE, known=MAP, agent="personality"):
    """Реплика хода в запросе к модели."""
    ports = Ports([words("Хорошо.")])
    ports.waypoints = lambda: known

    async def main():
        engine = engine_for(ports, Session(agent))
        await engine.run(Addressed(text, source))
        await settle(engine)

    asyncio.run(main())
    return ports.asked[0][0][-1]["content"].splitlines()[-1]


def note(*places):
    return kn.MAP_PLACES_NOTE.format(places=", ".join(places), back="")


@pytest.mark.parametrize("text, source, agent", [
    ("Робот, поезжай в холл", VOICE, "personality"), ("Робот, возвращайся на базу", VOICE, "personality"),
    ("Робот, покажи гостям столовую и холл", VOICE, "personality"),  # глагола езды нет, а места названы
    ("съезди в столовую", SOURCE_TELEGRAM, kn.TEXT_CHANNEL_AGENT),
])
def test_points_of_the_map_are_beside_the_request_to_go(text, source, agent):
    assert asked(text, source, agent=agent).endswith(note(*MAP))


@pytest.mark.parametrize("text, source", [("Робот, расскажи анекдот", VOICE), ("Робот, как дела?", VOICE)])
def test_other_requests_have_no_points(text, source):
    assert "точки карты" not in asked(text, source)


def test_map_is_unknown_and_nothing_is_said():
    assert "точки карты" not in asked("Робот, поезжай в холл", known=None)


def test_of_a_big_map_only_the_named_points():
    many = tuple(f"кабинет {number}" for number in range(201, 201 + kn.MAP_PLACES_MAX + 1))
    assert asked("Робот, поезжай в кабинет двести два", known=many).endswith(note("кабинет 202"))
    assert "точки карты" not in asked("Робот, поезжай на базу", known=many)
