"""Вещи, которые носят, в срезе тулов (rob_box_project#7610): «где мой рюкзак?», «куда я дел отвёртку?».

На карту такие вещи не ложатся. Робот запоминает их на обходе, и где видел последний раз, отвечает тот же тул ``map_items``.
"""

import pytest

from rob_box_dialog import knowledge as kn
from rob_box_dialog import tools_view
from rob_box_dialog import turn as turn_module
from rob_box_dialog.tools_view import map_item_tools
from test_map_item_slice_4369 import GO, ITEMS, LOOK, SPOKEN, TRIP, slice_of  # noqa: E402


@pytest.fixture(autouse=True)
def visible(monkeypatch):
    """Тулы карты у агента, как у робота."""
    for module in (tools_view, turn_module):
        tools_for = module.tools_for
        monkeypatch.setattr(module, "tools_for", lambda spec, owners=None, known=tools_for:
                            (*known(spec, owners), *SPOKEN, kn.FIND_TOOL))


@pytest.mark.parametrize("text", [
    "Робот, где мой рюкзак?", "Робот, где рюкзак?", "Робот, куда я дел отвёртку?", "Робот, ты не видел синюю сумку?",
    "Робот, не видел мои ключи?", "Робот, найди мою кружку", "Робот, помоги найти дрель", "Робот, куда ты положила ножницы?",
    "Робот, где моя гиря?", "Робот, где наши санки?", "Робот, где стремянка?", "Робот, не видел пылесос?", "Робот, где лыжи?", "Робот, где у нас огнетушитель?",
    "Робот, покажи мой рюкзак", "Робот, покажи, где моя куртка", "Робот, покажи мне мою отвёртку", "Робот, пришли фото стремянки",
])
def test_where_a_thing_is_opens_the_memory_and_the_look(text):
    names = slice_of(text)
    assert {ITEMS, LOOK} <= set(names)


@pytest.mark.parametrize("text", [
    "Робот, купи мне рюкзак", "Робот, расскажи про ключи", "Робот, где кухня?", "Робот, ты видел этот фильм?",
    "Робот, проводи меня туда, где кофе", "Робот, сколько времени на часах?", "Робот, куда поедем, мой друг?",
    "Робот, включи музыку в наушники", "Робот, покажи часы", "Робот, поставь чайник", "Робот, принеси тапки",
    "Робот, покажи пожарную машину", "Робот, покажи моё лицо", "Робот, это мой велосипед",
])
def test_a_thing_in_other_talk_opens_nothing(text):
    assert map_item_tools(text) == ()


def test_there_is_no_trip_to_a_thing():
    """Поездки к вещи нет: робот помнит место словами, а не точкой карты."""
    assert GO not in map_item_tools("Робот, съезди посмотри, где мой рюкзак")
    assert TRIP in slice_of("Робот, съезди на кухню посмотри, где мой рюкзак")
