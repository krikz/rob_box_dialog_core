"""Погода — из прогноза, а не из выдачи поиска.

27.12.2026 на «какая завтра погода в Москве» колонка сказала «днём девять-одиннадцать, без осадков»: поиск отдал прогноз на
20 октября, а ждали минус два и снег. Запрос о погоде узнаётся по словам, место — то, что в нём осталось, отвечает
Open-Meteo: ключа не просит и знает любой город. Чистый модуль: сеть даёт тот, кто зовёт (:data:`Fetch`).
"""

from __future__ import annotations

import re
from datetime import datetime
from typing import Any, Callable, Dict, FrozenSet, List, Mapping, Optional, Tuple
from urllib.parse import urlencode

#: Адрес → разобранный JSON; не вышло — исключение.
Fetch = Callable[[str], Mapping[str, Any]]

PLACES_URL = "https://geocoding-api.open-meteo.com/v1/search?"
FORECAST_URL = "https://api.open-meteo.com/v1/forecast?"
#: На сколько дней вперёд рассказывать: «на выходных», «на неделе».
DAYS = 7
#: Часы, по которым видно день: ночь, утро, день, вечер.
HOURS = (3, 9, 15, 21)
#: Столько жителей — уже город: других написаний не ищем. «В Париже» — это Париж, а не латвийская деревня Парижа.
A_CITY = 100_000

_WORD = re.compile(r"[a-zа-яё]+(?:-[a-zа-яё]+)*", re.IGNORECASE)
#: «Погода на Новый год» — а Новый Уренгой остаётся городом.
_HOLIDAY = re.compile(r"\bнов(?:ый|ого|ому|ым) год\w*|\bрождеств\w*|\bпраздник\w*|\bканикул\w*", re.IGNORECASE)
_ABOUT = ("погод", "осадк")
_SUN = ("закат", "восход", "рассвет")
#: «Время заката», «во сколько рассвет» — о солнце, «Рассвет мертвецов» — нет.
_SUN_NEAR = ("солнц", "врем", "сколько", "когда")
#: «Погода в доме» — песня, «почему меняется погода» — вопрос не о том, что за окном.
_NOT_ABOUT = (
    "песн", "нот", "аккорд", "текст", "слова", "фильм", "книг", "караоке", "midi", "rttl", "почему", "зачем", "отчего",
    "примет", "влия", "истори", "рекорд", "самы", "самая", "климат", "предсказ", "меняет", "анекдот", "стих", "поговорк",
    "послов", "загадк", "игр", "сервис", "приложен")
#: Слова запроса, которые не место: по началу.
_ASIDE = (
    *_ABOUT, *_SUN, *_SUN_NEAR, "прогноз", "температур", "воздух", "градус", "ощуща", "дожд", "снег", "ветер", "ветра", "влажн",
    "давлен", "облач", "мороз", "сегодня", "завтра", "послезавтра", "сейчас", "недел", "выходн", "дней", "дня", "день",
    "дни", "днем", "утр", "вечер", "ночь", "ночи", "сутки", "январ", "феврал", "март", "апрел", "мая", "май", "июн", "июл",
    "август", "сентябр", "октябр", "ноябр", "декабр", "понедельник", "вторник", "сред", "четверг", "пятниц", "суббот",
    "воскресен", "год", "точн", "подробн", "почасов", "ближайш", "гисметео", "gismeteo", "яндекс", "weather", "forecast",
    "today", "tomorrow", "росси", "город", "улиц", "какая", "какой", "какие", "будет", "ожида", "сводк", "данн")
_SMALL: FrozenSet[str] = frozenset("в во на для и о об по с со у к до от ли за из не как там the in for".split())

#: Коды погоды ВМО словами.
_SKY: Mapping[int, str] = {
    0: "ясно", 1: "почти ясно", 2: "переменная облачность", 3: "пасмурно", 45: "туман", 48: "туман с изморозью",
    51: "слабая морось", 53: "морось", 55: "сильная морось", 56: "ледяная морось", 57: "ледяная морось",
    61: "небольшой дождь", 63: "дождь", 65: "сильный дождь", 66: "ледяной дождь", 67: "сильный ледяной дождь",
    71: "небольшой снег", 73: "снег", 75: "сильный снег", 77: "мелкий снег", 80: "небольшой ливень", 81: "ливень",
    82: "сильный ливень", 85: "снегопад", 86: "сильный снегопад", 95: "гроза", 96: "гроза с градом", 99: "гроза с градом"}
_WEEKDAYS = ("пн", "вт", "ср", "чт", "пт", "сб", "вс")
_NEAR_DAYS = ("сегодня", "завтра", "послезавтра")

#: Чем кончается место в запросе («в Казани») → чем в словаре мест («Казань»): по порядку, что вероятнее.
_NOUN_ENDS: Tuple[Tuple[str, Tuple[str, ...]], ...] = (
    ("ске", ("ск",)), ("граде", ("град",)), ("бурге", ("бург",)), ("ове", ("ов", "ово")), ("еве", ("ев", "ево")),
    ("ине", ("ин", "ино", "ина")), ("оне", ("он", "она")), ("ах", ("и", "ы", "а")), ("ях", ("и",)), ("и", ("и", "ь", "я")),
    ("е", ("а", "", "е", "о", "я")), ("ы", ("а", "ы")), ("у", ("", "а", "у")))
_ADJECTIVE_ENDS: Tuple[Tuple[str, str], ...] = (
    ("нем", "ний"), ("ком", "кий"), ("гом", "гий"), ("ом", "ый"), ("ой", "ая"), ("ких", "кие"), ("ых", "ые"), ("их", "ие"))


def asked(query: str) -> Optional[str]:
    """Место из запроса о погоде: «погода в Москве завтра» → «Москве», не названо — «». Запрос не о погоде — ``None``."""
    words = _WORD.findall(_HOLIDAY.sub(" ", query or ""))
    plain = [word.lower().replace("ё", "е") for word in words]
    about = any(word.startswith(_ABOUT) for word in plain) or (
        any(word.startswith(_SUN) for word in plain) and any(word.startswith(_SUN_NEAR) for word in plain))
    if not about or any(word.startswith(_NOT_ABOUT) for word in plain):
        return None
    return " ".join(word for word, key in zip(words, plain) if key not in _SMALL and not key.startswith(_ASIDE))


def rows(query: str, fetch: Fetch, home: str) -> List[Dict[str, str]]:
    """Прогноз строкой выдачи поиска: сейчас, сегодня и завтра по часам и неделя. Места такого нет — пусто."""
    found = _place(asked(query) or home, fetch)
    if found is None:
        return []
    data = fetch(FORECAST_URL + urlencode({
        "latitude": found["latitude"], "longitude": found["longitude"], "timezone": "auto", "forecast_days": DAYS,
        "wind_speed_unit": "ms", "current": "temperature_2m,apparent_temperature,weather_code,wind_speed_10m",
        "hourly": "temperature_2m,weather_code",
        "daily": "weather_code,temperature_2m_min,temperature_2m_max,precipitation_probability_max,wind_speed_10m_max,"
                 "sunrise,sunset"}))
    where = ", ".join(dict.fromkeys(filter(None, (found["name"], found.get("admin1"), found.get("country")))))
    return [{"title": f"Прогноз погоды: {where}", "body": _told(data), "url": "https://open-meteo.com/"}]


def _place(name: str, fetch: Fetch) -> Optional[Mapping[str, Any]]:
    """Самое людное место с этим именем: Москва — та, что в России, а не в Айдахо."""
    found: List[Mapping[str, Any]] = []
    for spelled in _spellings(name):
        answer = fetch(PLACES_URL + urlencode({"name": spelled, "count": 10, "language": "ru"}))
        found += [row for row in answer.get("results") or () if _plain(row.get("name")) == _plain(spelled)]
        if any((row.get("population") or 0) >= A_CITY for row in found):
            break
    return max(found, key=lambda row: row.get("population") or 0, default=None)


def _spellings(name: str) -> List[str]:
    """Как место может зваться в словаре: «Нижнем Новгороде» — «Нижний Новгород», «Ростове-на-Дону» — «Ростов-на-Дону»."""
    *before, last = name.split() or [""]
    head = "".join(f"{_adjective(word)} " for word in before)
    noun, tail = (last, "") if "-на-" not in last else (last[:last.index("-на-")], last[last.index("-на-"):])
    ends = next(((end, ways) for end, ways in _NOUN_ENDS if noun.lower().endswith(end)), ("", ("",)))
    stem = noun[:len(noun) - len(ends[0])]
    return list(dict.fromkeys([*(f"{head}{stem}{way}{tail}" for way in ends[1]), name]))


def _adjective(word: str) -> str:
    for end, whole in _ADJECTIVE_ENDS:
        if word.lower().endswith(end):
            return word[:-len(end)] + whole
    return word


def _plain(name: Any) -> str:
    return str(name or "").lower().replace("ё", "е")


def _told(data: Mapping[str, Any]) -> str:
    now, hourly, daily = data["current"], data["hourly"], data["daily"]
    at = dict(zip(hourly["time"], zip(hourly["temperature_2m"], hourly["weather_code"])))
    lines = [f"Сейчас ({now['time'][-5:]}): {_warmth(now['temperature_2m'])}, ощущается как "
             f"{_warmth(now['apparent_temperature'])}, {_sky(now['weather_code'])}, ветер {now['wind_speed_10m']:.0f} м/с."]
    for index, day in enumerate(daily["time"]):
        date = datetime.fromisoformat(day)
        name = f"{_NEAR_DAYS[index]}, " if index < len(_NEAR_DAYS) else ""
        low, high = (_warmth(daily[f"temperature_2m_{edge}"][index]) for edge in ("min", "max"))
        line = (f"{name}{_WEEKDAYS[date.weekday()]} {date:%d.%m}: {low if low == high else f'от {low} до {high}'}, "
                f"{_sky(daily['weather_code'][index])}, вероятность осадков {daily['precipitation_probability_max'][index]} %, "
                f"ветер до {daily['wind_speed_10m_max'][index]:.0f} м/с")
        if index < 2:  # сегодня и завтра — ещё и по часам, что впереди
            hours = [(hour, *at[moment]) for hour, moment in ((hour, f"{day}T{hour:02d}:00") for hour in HOURS)
                     if moment in at and moment > now["time"]]
            line += "".join(f"; в {hour}:00 {_warmth(warmth)}, {_sky(code)}" for hour, warmth, code in hours)
            line += f"; восход {daily['sunrise'][index][-5:]}, закат {daily['sunset'][index][-5:]}"
        lines.append(line + ".")
    return "\n".join(lines)


def _warmth(value: float) -> str:
    """«−2», «0», «+5»: ноль — без знака."""
    whole = round(value)
    return f"{whole:+d}".replace("-", "−") if whole else "0"


def _sky(code: Any) -> str:
    return _SKY.get(int(code), "облачно")


__all__ = ["DAYS", "FORECAST_URL", "Fetch", "PLACES_URL", "asked", "rows"]
