"""Прочитанные надписи в срезе тулов (rob_box_project#7302): «где было написано про аптечку?», «подъедь к табличке».

Слово Шифу 26.12.2026 (ТГ 20:21Z): прочитанное «должно быть как-то в контексте ну или в карте где такое было написано».
Робот держит надписи в слое карты, тулы те же, что у предметов: перечень ``map_items`` и поездка ``go_to_map_item``.
Прочитать то, что перед роботом сейчас, - ``read_text``: слова о надписи открывают его сами.
"""

import pytest

from rob_box_dialog import knowledge as kn
from rob_box_dialog import tools_view
from rob_box_dialog import turn as turn_module
from rob_box_dialog.tools_view import map_item_tools
from test_map_item_slice_4369 import DRIVING, GO, ITEMS, SPOKEN, TRIP, slice_of  # noqa: E402

READ = kn.READ_TEXT_TOOL


@pytest.fixture(autouse=True)
def visible(monkeypatch):
    """Тулы карты и чтения у агента, как у робота."""
    for module in (tools_view, turn_module):
        tools_for = module.tools_for
        monkeypatch.setattr(module, "tools_for", lambda spec, owners=None, known=tools_for:
                            (*known(spec, owners), *SPOKEN, READ))


@pytest.mark.parametrize("text", [
    "Робот, где было написано про огнетушитель?", "Робот, где табличка «Склад»?", "Робот, далеко до той вывески?",
    "Робот, помнишь объявление про субботник?", "Робот, найди табличку с номером 312",
])
def test_where_it_was_written_opens_the_map_and_the_reading(text):
    names = slice_of(text)
    assert {ITEMS, READ} <= set(names)


@pytest.mark.parametrize("text", [
    "Робот, подъедь к табличке «Склад»", "Робот, поезжай к синей вывеске", "Робот, доедь до объявления",
    "Робот, поезжай туда, где написано «Склад»",
])
def test_a_trip_to_a_sign_puts_its_tool_first(text):
    assert slice_of(text)[0] == GO


def test_to_read_there_is_a_trip_to_the_place():
    """Едут к двери: надпись там ещё не прочитана, ехать к ней самой некуда. Прочтёт робот на месте."""
    names = slice_of("Робот, поезжай к двери и прочитай табличку")
    assert names[0] == TRIP and READ in names and GO not in names


@pytest.mark.parametrize("text", ["Робот, что тут написано?", "Робот, прочитай табличку", "Робот, кем написана песня?"])
def test_words_about_writing_alone_do_not_open_the_map(text):
    assert map_item_tools(text) == () and ITEMS not in slice_of(text)


def test_on_the_way_a_better_sign_is_named_without_a_verb():
    assert GO in slice_of("лучше к табличке «Склад»", trips=DRIVING)
