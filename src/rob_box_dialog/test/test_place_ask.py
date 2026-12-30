"""Комнаты называют по дороге, пока пишется карта: «это кухня», «запомни, тут спальня» - слова, срез и фразы карты."""

from types import SimpleNamespace

import pytest

from rob_box_dialog import knowledge as kn
from rob_box_dialog import phrases
from rob_box_dialog.address import VOICE
from rob_box_dialog.deadline import TurnDeadline
from rob_box_dialog.fact_dictation import dictated_fact
from rob_box_dialog.owners import OWNERS
from rob_box_dialog.place_ask import names_place
from rob_box_dialog.session import Session
from rob_box_dialog.turn import _Turn, offered_tools

SAVE = kn.WAYPOINT_SAVE_TOOL
NAMED = (
    "это кухня", "Робот, это кухня", "вот это у нас спальня", "тут детская", "здесь у нас гостиная", "а это кабинет папы",
    "это комната Маши", "это аудитория 101", "запомни, это кухня", "запомни, здесь детская комната", "это холл", "это большой зал",
    "это место называется мастерская",
)
OTHER = (
    "что это за комната", "какая это аудитория", "это кухня?", "это на кухне", "кто это там в коридоре", "это не кухня", "это залезло",
    "здесь на кухне вкусно пахнет", "где тут туалет", "это Маша", "запомни, что я не ем лук", "как это кухня поместилась", "спой это",
)


def slice_of(text):
    """Тулы хода сверх всегда-видимых."""
    ports = SimpleNamespace(map_items=lambda: None, trips_in_flight=lambda: ())
    session = Session("personality", owners=OWNERS)
    engine = SimpleNamespace(session=session, _ports=ports, chains={})
    offered = offered_tools(engine, _Turn("t1", 0, text, VOICE, TurnDeadline(60.0)), session.snapshot, ())
    assert len(offered) <= kn.TOOLS_VISIBLE_MAX
    return [tool.name for tool in offered]


@pytest.mark.parametrize("text", NAMED)
def test_a_place_is_named_without_the_word_remember(text):
    assert names_place(text)
    assert SAVE in slice_of(text)
    assert dictated_fact(text) is None, "это место, а не факт о человеке"


@pytest.mark.parametrize("text", OTHER)
def test_a_question_or_a_story_names_no_place(text):
    assert not names_place(text) and SAVE not in slice_of(text)


@pytest.mark.parametrize("text", ("назови это место кухней", "это место называем берлогой", "запомни это место как кухня"))
def test_any_name_goes_with_the_word_place(text):
    assert SAVE in slice_of(text)


def test_a_fact_with_a_room_in_it_is_still_a_fact():
    assert dictated_fact("запомни, что на кухне лежит сыр") == "на кухне лежит сыр"


@pytest.mark.parametrize("name, points, said", [
    ("дом", None, "Карта «дом» сохранена."),
    ("дом", "кухня, зал", "Карта «дом» сохранена. Знаю на ней: кухня, зал."),
    (None, "кухня", "Карта сохранена. Знаю на ней: кухня."),
    (None, "", "Карта сохранена."),
])
def test_the_finished_map_names_its_places(name, points, said):
    data = {kn.MAP_NAME_FIELD: name, kn.MAP_POINTS_FIELD: points}
    key = kn.MAP_TOOL_PHRASES["finish_mapping"]["done"].key(data)
    assert phrases.text(key, **data) == said


def test_the_name_is_heard_at_once():
    said = kn.TOOL_PHRASES[SAVE]["done"]
    assert phrases.text(said.key({"name": "детская"}), name="детская") == "Запомнил: детская."
    assert said.key({}) is None, "имени в ответе нет - «Готово.», как у всех"
