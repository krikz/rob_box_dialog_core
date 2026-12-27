"""Tests for rob_box_core.battery: сколько робот ещё простоит по напряжению шины (#4001, #4002, #5396).

Опорные точки - из журнала робота за 27.12.2026: разряд от провода зарядки до отключения плат.
"""

from __future__ import annotations

import math

import pytest

from rob_box_core import battery as b

#: Строки журнала ``perception`` 27.12.2026: (сглаженные вольты, минут до отключения Main и Vision в 08:34:40Z).
LOGGED = (
    (38.55, 29.4),
    (38.30, 25.4),
    (38.10, 19.3),
    (38.00, 16.3),
    (37.90, 13.3),
    (37.79, 10.3),
    (37.66, 7.2),
    (37.52, 5.2),
    (37.32, 3.2),
    (37.03, 1.2),
    (36.76, 0.2),
)


@pytest.mark.parametrize("volts, minutes", LOGGED)
def test_the_curve_repeats_the_real_discharge(volts, minutes):
    assert b.minutes_left(volts) == pytest.approx(minutes, abs=0.5)


def test_the_boards_went_down_at_zero_not_at_a_third():
    """Прежняя кривая в эту минуту говорила «31 %»."""
    assert b.voltage_to_percent(36.76) < 2.0


def test_consumers_warn_below_twenty_percent_with_minutes_to_spare():
    """Порог лица, шлема и ответов робота - 20 %: по замеру это шесть-семь минут до отключения."""
    left = [minutes for volts, minutes in LOGGED if b.voltage_to_percent(volts) < 20.0]
    assert 5.0 < max(left) < 8.0


def test_percent_is_a_share_of_the_standing_time():
    assert b.voltage_to_percent(41.0) == 100.0
    assert b.voltage_to_percent(37.5) == pytest.approx(100.0 * 5.0 / 34.0)
    assert b.voltage_to_fraction(37.5) == pytest.approx(5.0 / 34.0)


@pytest.mark.parametrize("volts", [36.7, 36.0, 1.0])
def test_below_empty_is_clamped_to_zero(volts):
    assert b.minutes_left(volts) == b.voltage_to_percent(volts) == b.voltage_to_fraction(volts) == 0.0


@pytest.mark.parametrize("volts", [41.0, 42.0, 100.0])
def test_above_full_is_clamped_to_full(volts):
    assert b.minutes_left(volts) == b.FULL_MINUTES
    assert b.voltage_to_fraction(volts) == 1.0


@pytest.mark.parametrize("volts", [None, 0, 0.0, -1.0, float("nan"), float("inf"), "abc"])
def test_no_data_is_none(volts):
    assert b.minutes_left(volts) is None
    assert b.voltage_to_percent(volts) is None
    assert b.voltage_to_fraction(volts) is None
    assert b.on_charger(volts) is False


def test_the_table_goes_up_in_volts_and_in_minutes():
    volts = [v for v, _ in b.DISCHARGE]
    minutes = [m for _, m in b.DISCHARGE]
    assert volts == sorted(set(volts))
    assert minutes == sorted(set(minutes))


def test_the_charger_is_seen_by_volts():
    """На проводе за пять суток было 40.7-41.1 В; через полторы минуты без него - уже 39.3 В."""
    assert b.on_charger(40.7) and b.on_charger(41.1)
    assert not b.on_charger(39.32)


def test_valid_voltage():
    assert b.valid_voltage(41.0) == 41.0
    assert b.valid_voltage("41.5") == 41.5
    for bad in (None, 0, -2.0, float("nan"), float("inf"), "x"):
        assert b.valid_voltage(bad) is None
    assert not math.isnan(b.valid_voltage(1e-3))
