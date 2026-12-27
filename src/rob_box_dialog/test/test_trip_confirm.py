"""Режим подтверждения поездок по слову человека (``trip_confirm``, ADR-0165 §9.3).

Слово владельца 27.12.2026 (Telegram, 06:05Z): «можно ему сказать чтоб не переспрашивал и будет ехать без подтверждения,
ну и можно попросить чтобы всегда с подтверждением и тогда будет спрашивать».
"""

import pytest

from rob_box_dialog.trip_confirm import ALWAYS, NEVER, asks_to_go, lasts, mode_once, mode_told


@pytest.mark.parametrize("text", [
    "не переспрашивай", "больше не переспрашивай", "не надо меня каждый раз переспрашивать", "езди без подтверждения",
    "теперь без подтверждения", "не спрашивай подтверждения", "не спрашивай перед поездкой", "хватит переспрашивать",
    "отключи подтверждение", "выключи режим подтверждения", "можешь не переспрашивать", "езди сразу, не спрашивай",
    "не надо спрашивать, поехали ли",
])
def test_robot_is_told_to_ride_without_asking(text):
    assert mode_told(text) == NEVER


@pytest.mark.parametrize("text", [
    "всегда спрашивай", "всегда переспрашивай", "всегда с подтверждением", "перед поездкой спрашивай",
    "спрашивай, прежде чем ехать", "включи подтверждение", "включи режим подтверждения", "езди с подтверждением",
    "спрашивай меня перед каждой поездкой", "ну давай ты теперь будь всегда с подтверждением",
])
def test_robot_is_told_to_ask_before_every_trip(text):
    assert mode_told(text) == ALWAYS


@pytest.mark.parametrize("text", [
    "не спрашивай", "спрашивай", "всегда спрашивай у людей, как дела", "в каждой спрашивай, не нужна ли газета",
    "про газету больше не спрашивай", "почему ты переспрашиваешь", "ты всегда переспрашиваешь",
    "как включить режим подтверждения", "не переспрашивай, как меня зовут", "поезжай в холл", "поехали", "не надо ехать",
    "выключи", "хватит", "",
])
def test_other_words_do_not_change_the_mode(text):
    assert mode_told(text) == ""


def test_after_the_question_of_the_robot_a_bare_do_not_ask_is_about_trips():
    assert mode_told("не спрашивай", offered=True) == mode_told("да, и больше не спрашивай", offered=True) == NEVER


@pytest.mark.parametrize("text, mode, forever", [
    ("поезжай в холл, не переспрашивай", NEVER, False), ("съезди в столовую без подтверждения", NEVER, False),
    ("поезжай в холл и больше не переспрашивай", NEVER, True), ("съезди в столовую, но с подтверждением", ALWAYS, False),
    ("объедь столовую и холл, про газету больше не спрашивай", "", True), ("поезжай в холл", "", False),
])
def test_words_beside_the_request_are_about_this_trip(text, mode, forever):
    assert mode_once(text) == mode and lasts(text) is forever


@pytest.mark.parametrize("said, asks", [
    ("Поехать в холл?", True), ("Ехать в столовую, а потом в холл? Подтвердите.", True), ("Хорошо. Едем в холл?", True),
    ("Хотите, чтобы я поехал в холл?", True), ("Подтвердите, пожалуйста, поездку в холл.", True),
    ("Поехать в холл первый или второй?", False), ("Куда ехать?", False), ("В каком порядке ехать?", False),
    ("Еду в холл.", False), ("Как дела?", False), ("", False),
])
def test_robot_asks_whether_to_go(said, asks):
    assert asks_to_go(said) is asks
