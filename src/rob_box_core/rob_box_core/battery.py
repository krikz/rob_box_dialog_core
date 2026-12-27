"""Заряд батареи робота по напряжению шины: единственное место знания (#4001, #4002, #5396).

Потребители импортируют отсюда, а не держат свои копии (ADR-0148, «знание живёт в одном модуле»):
``rob_box_perception.battery_state`` (топик ``/battery_state``, предупреждения) и ``rob_box_mcp_tools``
(``battery_percent`` в контексте Личности, ответ о заряде). Модуль ROS-free, только stdlib.

Железо (этикетка, фото от товарища Шифу, 28.10.2026): две гироскутерные батареи smartONE «Lithium-ion Power Battery»,
Model 10S2P, 36 V nominal, Limited Charging Voltage 42 V, соединены ПАРАЛЛЕЛЬНО. Химия Li-ion (ячейки 18650), НЕ LiPo.

Шкала. Процент - доля времени, которое робот ещё простоит, а не химический заряд ячейки. До 27.12.2026 здесь стояла
типичная кривая NMC 18650 (3.2 В на банку - ноль), и при «31 %» платы погасли. :data:`DISCHARGE` - тот самый разряд:
строка «батарея … В» узла ``perception`` раз в минуту, от провода зарядки до отключения Main и Vision.

* В езде шина проседает, и остаток выходит меньше, чем стоя, - ток и правда больше. Провалы сглаживает публикатор.
* На зарядке (:func:`on_charger`) вольты говорят о зарядном устройстве, а не о батарее: после полного разряда шина
  сразу показала 40.7 В. «100 %» на проводе значит «питания хватает», а не «батарея набрала».
* Кривая - этой батареи. Сменили её - снять ряд заново: ``{container="perception"} |= "батарея "`` в Loki.

Контракт: ``volts`` пусто / NaN / ``<= 0`` -> ``None`` («нет данных», это НЕ «разряжена»); вне таблицы - зажим по краям.
"""

from __future__ import annotations

import math
from typing import Optional, Tuple

#: Разряд 27.12.2026: (вольт на шине, минут до отключения плат). Робот стоит, платы работают, моторы молчат; вольты
#: сглажены, как в ``/battery_state`` (EMA 45 с). По возрастанию.
DISCHARGE: Tuple[Tuple[float, float], ...] = (
    (36.7, 0.0),
    (37.0, 1.0),
    (37.2, 2.0),
    (37.3, 3.0),
    (37.4, 4.0),
    (37.5, 5.0),
    (37.6, 6.0),
    (37.7, 8.0),
    (37.8, 10.5),
    (37.9, 13.5),
    (38.0, 16.5),
    (38.1, 19.5),
    (38.2, 22.5),
    (38.3, 25.5),
    (38.6, 30.0),
    (39.0, 32.0),
    (41.0, 34.0),
)

#: Сколько робот стоит без провода после полной зарядки, минут: это и есть 100 %.
FULL_MINUTES: float = DISCHARGE[-1][1]
#: Столько на шине бывает только с проводом: без него за полторы минуты - ниже 39.5 В, а на зарядке за пять суток
#: (22-27.12.2026, семь тысяч минутных строк журнала) ниже 40.6 В не было.
CHARGER_VOLTAGE: float = 40.0


def valid_voltage(value) -> Optional[float]:
    """Вольты -> float либо ``None``, если это не осмысленное напряжение."""
    try:
        volts = float(value)
    except (TypeError, ValueError):
        return None
    if math.isnan(volts) or math.isinf(volts) or volts <= 0.0:
        return None
    return volts


def on_charger(volts) -> bool:
    """Робот стоит на зарядке: такого напряжения без провода не бывает. Нет данных - ``False``."""
    volts = valid_voltage(volts)
    return volts is not None and volts >= CHARGER_VOLTAGE


def minutes_left(volts) -> Optional[float]:
    """Сколько минут робот ещё простоит, пока платы не погаснут; ``None`` - нет данных (см. контракт модуля)."""
    volts = valid_voltage(volts)
    if volts is None:
        return None
    if volts <= DISCHARGE[0][0]:
        return 0.0
    for (v0, m0), (v1, m1) in zip(DISCHARGE, DISCHARGE[1:]):
        if volts <= v1:
            return m0 + (m1 - m0) * (volts - v0) / (v1 - v0)
    return FULL_MINUTES


def voltage_to_percent(volts) -> Optional[float]:
    """Вольты шины -> проценты 0..100; ``None`` - нет данных."""
    minutes = minutes_left(volts)
    return None if minutes is None else 100.0 * minutes / FULL_MINUTES


def voltage_to_fraction(volts) -> Optional[float]:
    """Вольты шины -> доля заряда 0..1 (ROS-конвенция ``BatteryState.percentage``)."""
    percent = voltage_to_percent(volts)
    return None if percent is None else percent / 100.0
