"""Будильник и отмена словами, которые слышно правильно (ADR-0182; робот №41, 28.12.2026, журнал 17:44Z)."""

from datetime import datetime

import pytest

from rob_box_dialog.later import Later
from rob_box_dialog.later_ask import WAKE_UP


class Clock:
    def __init__(self):
        self.now = datetime(2026, 12, 28, 20, 20).timestamp()

    def __call__(self):
        return self.now


def book():
    clock = Clock()
    return Later("", clock, steady=clock, people=lambda: ("Лотман",))


@pytest.mark.parametrize("args", [
    {"do": "act", "when": "в семь утра", "what": "разбуди меня в семь утра", "promise": "разбужу вас в семь утра"},  # №41 дословно
    {"do": "act", "when": "в семь утра", "what": "разбуди меня", "promise": "разбужу вас"},
])
def test_wake_me_is_an_alarm_even_with_the_hour_in_the_request(args):
    """Модель пишет час и в ``what``: «разбуди меня в семь утра» было делом «разбужу вас» без повтора, если не проснулись."""
    plans = book()
    assert plans.call(args, heard="разбуди меня в семь утра").said == "Напомню завтра в семь утра: пора вставать."
    assert [(deed.kind, deed.text) for deed in plans.items] == [("remind", WAKE_UP)]


def test_cancel_the_alarm_is_not_about_a_message_to_pass():
    """«Отмени будильник», а рядом «передай Лотману…»: «Подходит не одно… О каком речь?» вместо отмены."""
    plans = book()
    plans.call({"do": "act", "when": "в семь утра", "what": "разбуди меня"}, heard="разбуди меня в семь утра")
    plans.call({"do": "remind", "when": "когда увидишь Лотмана", "what": "ключи у вахтёра"}, heard="когда увидишь Лотмана, передай, что ключи у вахтёра")
    assert plans.call({"do": "cancel", "what": "будильник"}, heard="отмени будильник").said == (
        "Отменил: будильник завтра в семь утра.")
    assert [deed.text for deed in plans.items] == ["ключи у вахтёра"]


def test_a_promise_cancelled_does_not_sound_like_a_promise():
    """«Отменил: завтра в семь утра разбужу вас» на слух - снова обещание."""
    plans = book()
    plans.call({"do": "act", "when": "через 10 минут", "what": "поезжай в столовую", "promise": "поеду в столовую"})
    plans.call({"do": "act", "when": "через 20 минут", "what": "поезжай в холл", "promise": "поеду в холл"})
    said = plans.call({"do": "cancel", "what": "столовая"}, heard="не надо в столовую").said
    assert said == "Отменил обещание: через десять минут поеду в столовую."
    assert plans.call({"do": "cancel", "what": "все"}, heard="отмени всё").said == "Отменил обещание: через двадцать минут поеду в холл."


def test_two_promises_at_once():
    plans = book()
    plans.call({"do": "act", "when": "через 10 минут", "what": "поезжай в столовую", "promise": "поеду в столовую"})
    plans.call({"do": "act", "when": "через 20 минут", "what": "поезжай в холл", "promise": "поеду в холл"})
    assert plans.call({"do": "cancel", "what": "все"}, heard="отмени всё").said.startswith("Отменил обещания: ")


def test_a_timer_is_cancelled_as_before():
    plans = book()
    plans.call({"do": "timer", "when": "5 минут"})
    assert plans.call({"do": "cancel", "what": "таймер"}, heard="отмени таймер").said == "Отменил: таймер на пять минут."
