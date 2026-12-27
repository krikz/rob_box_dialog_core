"""«Проведи гостей в столовую» - просьба ехать, а не повод спросить «Поехать?» (``tools_view.escort_asked``).

Живая модель на сухом стенде 27.12.2026: на «встреть гостей в холле и проведи их …» робот 6 раз из 6 переспрашивал.
"""

import pytest

from rob_box_dialog import knowledge as kn
from rob_box_dialog.tools_view import asked_trip_tools, escort_asked, motion_named, tour_asked

GO = "navigate_to_waypoint"


@pytest.mark.parametrize("text", [
    "Робот, проведи гостей в столовую", "Робот, проводи меня до столовой", "Робот, отведи их, пожалуйста, в холл",
    "Робот, встреть гостей в холле и проводи их в столовую", "Робот, сопроводи этих двух гостей в аудиторию сто один",
    "Робот, проведи нам экскурсию по этажу", "Робот, проведите нас по этажу",
    "Робот, сейчас в холл войдут двое гостей: встреть их, поздоровайся и проведи по этажу, расскажи про места",
])
def test_to_lead_people_is_to_drive(text):
    assert escort_asked(text) and motion_named(text) and GO in asked_trip_tools(text)


@pytest.mark.parametrize("text", [
    "Робот, проведи опрос среди гостей", "Робот, проведи у нас урок", "Робот, проведи студентам лекцию",
    "Робот, проводи время с пользой", "Робот, проведи тест динамиков", "Робот, гостей проводили?", "Робот, отведи взгляд",
    "Робот, проведи урок по музыке", "",
])
def test_other_leading_is_not_a_trip(text):
    assert not escort_asked(text) and GO not in asked_trip_tools(text)


@pytest.mark.parametrize("text, tour", [
    ("Робот, встреть гостей в холле и проведи по этажу", True), ("Робот, проведи нам экскурсию", True),
    ("Робот, проводи нас по всему этажу", False), ("Робот, проведи гостей в столовую", False), ("Робот, объедь этаж", False),
])
def test_tour_of_the_floor_names_no_places(text, tour):
    assert tour_asked(text) is tour


def test_forms_are_whole_words_in_lower_case():
    for word in (*kn.ESCORT_FORMS, *kn.ESCORTED, *kn.ESCORT_STOPS):
        assert word == word.lower().replace("ё", "е") and " " not in word
