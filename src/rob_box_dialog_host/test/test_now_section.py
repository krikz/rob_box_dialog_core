"""Раздел ``now``: день и час по поясу робота; кривой пояс ход не роняет."""

from datetime import datetime, timedelta, timezone

import pytest

from rob_box_dialog.clock_ask import moment_told
from rob_box_dialog.knowledge import CONTEXT_SECTIONS
from rob_box_dialog_host import now_section as module
from rob_box_dialog_host.now_section import TIMEZONE_ENV, now_section

AT = datetime(2026, 12, 27, 22, 30, tzinfo=timezone.utc)


class _Clock(datetime):
    @classmethod
    def now(cls, tz=None):
        return AT.astimezone(tz) if tz else AT.replace(tzinfo=None)


@pytest.mark.parametrize("zone, told", [
    ("Europe/Moscow", "понедельник, 28 декабря 2026, 01:30"),  # в Москве уже завтра
    ("", "воскресенье, 27 декабря 2026, 22:30"),
    ("Mars/Olympus_Mons", "воскресенье, 27 декабря 2026, 22:30"),
])
def test_the_day_is_told_in_the_robots_timezone(monkeypatch, zone, told):
    if zone == "Europe/Moscow":  # базы поясов у Питона на Windows может и не быть
        monkeypatch.setattr(module, "ZoneInfo", lambda name: timezone(timedelta(hours=3), name))
    monkeypatch.setattr(module, "datetime", _Clock)
    monkeypatch.setenv(TIMEZONE_ENV, zone)
    assert now_section() == {"now": told}


@pytest.mark.parametrize("text, told", [
    ("Который час?", "воскресенье, 27 декабря 2026, 22:30"),
    ("Что на завтрак?", "воскресенье, 27 декабря 2026, 22:30"),  # «завтрак» — не «завтра»
    ("Запомни: вчера и позавчера катались", "воскресенье, 27 декабря 2026, 22:30; позавчера — пятница, 25 декабря 2026; "
                                             "вчера — суббота, 26 декабря 2026"),
    ("Что у нас на завтрашнее утро?", "воскресенье, 27 декабря 2026, 22:30; завтра — понедельник, 28 декабря 2026"),
    ("А послезавтра?", "воскресенье, 27 декабря 2026, 22:30; послезавтра — вторник, 29 декабря 2026"),
])
def test_a_day_named_by_a_word_comes_with_its_date(monkeypatch, text, told):
    """«Вчера» и «завтра» в числа переводит код: 2.01.2027 модель ошиблась на сутки и так и записала."""
    monkeypatch.setattr(module, "datetime", _Clock)
    monkeypatch.setenv(TIMEZONE_ENV, "")
    assert now_section(text) == {"now": told}


def test_the_section_is_known_to_the_snapshot():
    assert set(now_section()) <= set(CONTEXT_SECTIONS) and moment_told(AT).startswith("воскресенье")
