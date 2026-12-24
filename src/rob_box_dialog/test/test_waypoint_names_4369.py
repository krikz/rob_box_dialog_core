"""Имя в падеже человека: клички предметов карты (rob_box_project#4369) и точки реестра (#5705).

Робот придумывает предмету кличку сам («Огонёк», «Рыжий»), человек говорит её в падеже: «как там Огонька», «поезжай к
Рыжему», «что рядом с Рыжим». Сопоставление - по форме слова (``waypoint_names``), то же, что у точек карты; у робота
в ``rob_box_mcp_tools`` лежит копия этого файла, равенство держит его тест.
"""

import pytest

from rob_box_dialog.waypoint_names import Match, resolve, same_word, tokens

ITEMS = ("Барсик", "Огонёк", "Рыжий", "Тёмная туча", "Уголёк")
PLACES = ("столовая", "лестница", "холл", "конец коридора", "аудитория 101", "аудитория 103")


@pytest.mark.parametrize("said, name", [
    ("огонька", "огонек"), ("огоньком", "огонек"), ("уголька", "уголек"), ("угольку", "уголек"),
    ("пальца", "палец"), ("конца", "конец"), ("санузла", "санузел"),
])
def test_a_fleeting_vowel_may_leave_a_soft_sign(said, name):
    """На месте беглой «ё» бывает мягкий знак: «огонёк» - «огонька», но «конец» - «конца»."""
    assert same_word(said, name) and same_word(name, said)


@pytest.mark.parametrize("said, name", [
    ("рыжим", "рыжий"), ("рыжих", "рыжий"), ("темным", "темный"), ("темных", "темный"), ("темным", "темная"),
    ("большим", "большой"), ("синим", "синяя"),
])
def test_an_adjective_is_known_in_every_case(said, name):
    assert same_word(said, name) and same_word(name, said)


@pytest.mark.parametrize("one, other", [
    ("максим", "макс"), ("максим", "макса"), ("зал", "зола"), ("диван", "дива"), ("рыжик", "рыжий"),
    ("101", "1010"), ("201а", "201"),
])
def test_different_words_stay_different(one, other):
    """«-им» - окончание прилагательного, а не имени: «Максим» не «Макс»."""
    assert not same_word(one, other) and not same_word(other, one)


@pytest.mark.parametrize("spoken, name", [
    ("Барсик", "Барсик"), ("к Барсику", "Барсик"), ("Барсиком", "Барсик"), ("до Огонька", "Огонёк"),
    ("к Угольку", "Уголёк"), ("к рыжему", "Рыжий"), ("рыжим", "Рыжий"), ("к тёмной туче", "Тёмная туча"),
])
def test_a_nickname_is_found_as_people_say_it(spoken, name):
    assert resolve(spoken, ITEMS) == Match(name)


@pytest.mark.parametrize("spoken, name", [
    ("в столовую", "столовая"), ("к лестнице", "лестница"), ("в конце коридора", "конец коридора"),
    ("в 101", "аудитория 101"), ("аудитория номер 103", "аудитория 103"),
])
def test_places_are_found_as_before(spoken, name):
    assert resolve(spoken, PLACES) == Match(name)


def test_several_or_none_are_not_guessed():
    assert resolve("к аудитории", PLACES) == Match(None)
    assert resolve("Рыжик", ITEMS) == Match(None), "«Рыжик» и «Рыжий» - разные клички"
    twins = ("кухня", "кухни")
    assert resolve("на кухню", twins) == Match(None, twins)
    assert tokens("Огонёк-2") == ("огонек", "2")
