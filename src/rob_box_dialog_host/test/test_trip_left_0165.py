"""Остаток пути идущей поездки: тема тула навигации - порт хода (ADR-0165 §9.5)."""

import json

import pytest

from rob_box_dialog_host import trip_left as tl
from rob_box_dialog_host.dialog_v2_ports import V2Ports


class Clock:
    now = 100.0

    def __call__(self):
        return self.now


def test_message_carries_meters_and_the_end_of_the_trip():
    assert json.loads(tl.payload(12.3456)) == {"version": 1, "left_m": 12.35}
    assert tl.parse(tl.payload(12.3456)) == 12.35
    assert json.loads(tl.payload(None)) == {"version": 1, "left_m": None} and tl.parse(tl.payload(None)) is None


@pytest.mark.parametrize("text", [
    tl.payload(0.0),  # так навигация отвечает, пока плана нет: «почти на месте» было бы неправдой
    '{"left_m": -1}', '{"left_m": true}', '{"left_m": "12"}', '{"left_m": NaN}', '{"left_m": Infinity}', "{}", "[1]",
    "12", "не json", None,
])
def test_what_is_not_a_way_is_not_known(text):
    assert tl.parse(text) is None


def test_last_number_lives_while_navigation_talks():
    clock = Clock()
    left = tl.TripLeft(clock)
    assert left.meters() is None, "ещё не ехал"
    left.feed(tl.payload(12.0))
    clock.now += tl.FRESH_S
    assert left.meters() == 12.0
    clock.now += 0.1
    assert left.meters() is None, "навигация замолчала"


def test_end_of_the_trip_forgets_the_number_at_once():
    left = tl.TripLeft(Clock())
    left.feed(tl.payload(0.4))
    left.feed(tl.payload(None))
    assert left.meters() is None, "следующая поездка не начнётся с «почти на месте»"


def test_host_gives_the_turn_the_way_left():
    left = tl.TripLeft(Clock())
    left.feed(tl.payload(7.5))
    assert V2Ports(None, None, None, None, trip_left=left.meters).trip_left() == 7.5
    assert V2Ports(None, None, None, None).trip_left() is None, "хост без темы - не знает"


def test_start_of_the_trip_is_counted_and_carries_no_meters():
    """Начало поездки - слово «поехал», а не число: путь в этот миг может быть ещё от прежней цели."""
    left = tl.TripLeft(Clock())
    for text in (tl.payload(12.0), tl.payload(None), "{}", "[1]", "не json", None, '{"started": 1}'):
        left.feed(text)
    assert left.starts == 0
    left.feed(tl.payload(None, started=True))
    assert left.starts == 1 and left.meters() is None
    left.feed(tl.payload(None, started=True))
    assert left.starts == 2


def test_host_gives_the_turn_the_count_of_starts():
    left = tl.TripLeft(Clock())
    ports = V2Ports(None, None, None, None, trip_starts=lambda: left.starts)
    left.feed(tl.payload(None, started=True))
    assert ports.trip_starts() == 1
    assert V2Ports(None, None, None, None).trip_starts() == 0, "хост не считает - окно старта идёт до конца"
