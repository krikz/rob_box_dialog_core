"""Погода — из прогноза, а не из выдачи поиска.

27.12.2026 на «какая завтра погода в Москве» колонка сказала «днём девять-одиннадцать, без осадков»: поиск отдал прогноз на
20 октября, а ждали минус два и снег. Запрос о погоде узнаётся по словам, место — то, что в нём осталось, отвечает
Open-Meteo: ключа не просит и знает любой город. Чистый модуль: сеть даёт тот, кто зовёт (:data:`Fetch`).
"""

from __future__ import annotations

import re
from datetime import datetime
from typing import Any, Callable, Dict, FrozenSet, List, Mapping, Optional, Sequence, Tuple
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
#: Сколько мест искать в словаре, пока не найдётся: запрос пишет модель, и место в нём — не всё, что осталось.
TRIES = 4

_WORD = re.compile(r"[a-zа-яё]+(?:-[a-zа-яё]+)*", re.IGNORECASE)
#: «Погода на Новый год» — а Новый Уренгой остаётся городом.
_HOLIDAY = re.compile(r"\bнов(?:ый|ого|ому|ым) год\w*|\bрождеств\w*|\bпраздник\w*|\bканикул\w*", re.IGNORECASE)
_ABOUT = ("погод", "осадк")
_SUN = ("закат", "восход", "рассвет")
#: «Время заката», «во сколько рассвет» — о солнце, «Рассвет мертвецов» — нет.
_SUN_NEAR = ("солнц", "врем", "сколько", "когда")
#: «Погода в доме» — песня, «почему меняется погода» — вопрос не о том, что за окном.
_NOT_ABOUT = (
    "песн", "нот", "аккорд", "текст", "слова", "фильм", "книг", "караоке", "midi", "rttl", "почему", "зачем",
    "отчего", "примет", "влия", "истори", "рекорд", "самы", "самая", "климат", "предсказ", "меняет", "анекдот",
    "стих", "поговорк", "послов", "загадк", "игр", "сервис", "приложен")
#: Слова запроса, которые не место: по началу.
_ASIDE = (
    *_ABOUT, *_SUN, *_SUN_NEAR, "прогноз", "температур", "воздух", "градус", "ощуща", "дожд", "снег", "ветер",
    "ветра", "ветрен", "влажн", "давлен", "облач", "мороз", "холод", "тепло", "тепла", "жарк", "скольз", "гололед",
    "гроза", "грозу", "грозы", "зонт", "сегодня", "завтра", "послезавтра", "сейчас", "недел", "выходн", "дней", "дня",
    "день", "дни", "днем", "утр", "вечер", "ночь", "ночи", "сутки", "понедельник", "вторник", "сред", "четверг",
    "пятниц", "суббот", "год", "точн", "подробн", "почасов", "ближайш", "гисметео", "gismeteo", "яндекс", "weather",
    "forecast", "today", "tomorrow", "росси", "улиц", "какая", "какой", "какие", "будет", "ожида", "сводк", "данн",
    "брать", "взять", "нужен", "ночн", "дневн", "суточн", "минимальн", "максимальн", "текущ", "актуальн", "метео",
    "поселок", "поселк", "горнолыжн")
#: ...и целиком: «в мае» — время, а в Майкопе — место; так же Апрелевка, Воскресенск, Городец, Солнечногорск, Курортное.
_ASIDE_WHOLE = re.compile(
    r"(?:январ|феврал|апрел|июн|июл|сентябр|октябр|ноябр|декабр)[ьяею]|(?:март|август|город|курорт)[аеу]?|ма[йяею]|"
    r"воскресень[еяю]|солнечн(?:о|ая|ый|ое|ые|ую|ой)")
#: «Ставропольский край Кисловодск»: города в словаре зовутся без края и области.
_REGION = re.compile(r"(?:республик\w* [\w-]+|[\w-]+(?:ая|ой|ую|ий|ый|ого|ом) (?:автономн\w+ )?(?:област|кра[йяею]|округ|район)\w*)",
                     re.IGNORECASE)
_SMALL: FrozenSet[str] = frozenset("в во на для и о об по с со у к до от ли за из не как что там the in for".split())

#: Коды погоды ВМО словами.
_SKY: Mapping[int, str] = {
    0: "ясно", 1: "почти ясно", 2: "переменная облачность", 3: "пасмурно", 45: "туман", 48: "туман с изморозью",
    51: "слабая морось", 53: "морось", 55: "сильная морось", 56: "ледяная морось", 57: "ледяная морось",
    61: "небольшой дождь", 63: "дождь", 65: "сильный дождь", 66: "ледяной дождь", 67: "сильный ледяной дождь",
    71: "небольшой снег", 73: "снег", 75: "сильный снег", 77: "мелкий снег", 80: "небольшой ливень", 81: "ливень",
    82: "сильный ливень", 85: "снегопад", 86: "сильный снегопад", 95: "гроза", 96: "гроза с градом", 99: "гроза с градом"}
#: Меньше стольких процентов — какими словами. Одно число модель толковала наоборот: 29.12 на 60 % — «осадки
#: маловероятны, всего около шестидесяти процентов».
_CHANCES = ((10, "без осадков"), (30, "осадки маловероятны"), (55, "возможны осадки"), (85, "осадки вероятны"),
            (101, "осадки почти наверняка"))
_WEEKDAYS = ("пн", "вт", "ср", "чт", "пт", "сб", "вс")
_NEAR_DAYS = ("сегодня", "завтра", "послезавтра")

#: Чем кончается место в запросе («в Казани») → чем в словаре мест («Казань»): по порядку, что вероятнее.
_NOUN_ENDS: Tuple[Tuple[str, Tuple[str, ...]], ...] = (
    ("ске", ("ск",)), ("граде", ("град",)), ("бурге", ("бург",)), ("ове", ("ов", "ово")), ("еве", ("ев", "ево")),
    ("ине", ("ин", "ино", "ина")), ("оне", ("он", "она")), ("вце", ("вец",)), ("ьце", ("ец",)),
    ("поле", ("поль", "пол")), ("авле", ("авль",)), ("дале", ("даль",)), ("меле", ("мель",)), ("ыре", ("ырь", "ыр")), ("дце", ("дец",)),
    ("жке", ("жка", "жок")), ("ае", ("ай", "ая")), ("ое", ("ой", "ое")), ("ее", ("ей", "ее")),
    ("е", ("а", "", "е", "о", "я", "ь")), ("ком", ("кий", "кой", "кое")), ("ном", ("ный", "ной", "ное")),
    ("нем", ("ний",)), ("ом", ("ый", "ой")), ("ой", ("ая", "ой")), ("ах", ("и", "ы", "а")), ("ях", ("и", "я")), ("и", ("и", "ь", "я")),
    ("ы", ("а", "ы")), ("у", ("", "а", "у")))
_ADJECTIVE_ENDS: Tuple[Tuple[str, str], ...] = (
    ("ольшом", "ольшой"), ("ухом", "ухой"), ("иевом", "иев"), ("иеве", "иев"), ("нем", "ний"), ("чем", "чий"),
    ("ком", "кий"), ("гом", "гий"), ("ом", "ый"), ("ней", "няя"), ("ой", "ая"), ("ких", "кие"), ("ых", "ые"), ("их", "ие"))
#: Чьи области узнаются и без страны.
_NEAR = ("Россия", "Украина")
#: Не нашлась «Новая Ляля» — деревню «Новая» не искать.
_DESCRIBES = re.compile(r"(?:[оыи]й|[оеыи]е|[ая]я|[оеыи]м|[ыи]х|[ую]ю)$", re.IGNORECASE)
#: Как место зовут — и как оно записано в словаре: разговорное, одноимённое с деревней, без русского имени в словаре.
_KNOWN_AS: Mapping[str, str] = {
    "питер": "Санкт-Петербург", "петербург": "Санкт-Петербург", "спб": "Санкт-Петербург", "мск": "Москва",
    "екб": "Екатеринбург", "ростов": "Ростов-на-Дону", "нижнем": "Нижний Новгород", "челны": "Набережные Челны",
    "комсомольск": "Комсомольск-на-Амуре", "орле": "Орёл", "крым": "Симферополь", "подмосковье": "Москва",
    "мурманск": "Murmansk", "ставрополь": "Stavropol’", "алма-ата": "Алматы", "анталья": "Анталия",
    "шарм-эш-шейх": "Шарм-эль-Шейх", "шарм-аль-шейх": "Шарм-эль-Шейх", "гоа": "Панаджи", "бали": "Денпасар",
    # куда ездят кататься: самого курорта в словаре нет, а посёлок рядом — есть
    "роза хутор": "Эсто-Садок", "чегет": "Терскол", "азау": "Терскол", "игора": "Сосново", "сорочаны": "Яхрома"}
#: Одноимённых много, а спрашивают об этом: горы над Сочи, а не посёлок на Вятке, хоть он и больше.
_FAMED: Mapping[str, str] = {"красная поляна": "Краснодарский край"}


def asked(query: str) -> Optional[str]:
    """Место из запроса о погоде: «погода в Москве завтра» → «Москве», не названо — «». Запрос не о погоде — ``None``."""
    words = _WORD.findall(_HOLIDAY.sub(" ", query or ""))
    plain = [word.lower().replace("ё", "е") for word in words]
    about = any(word.startswith(_ABOUT) for word in plain) or (
        any(word.startswith(_SUN) for word in plain) and any(word.startswith(_SUN_NEAR) for word in plain))
    if not about or any(word.startswith(_NOT_ABOUT) for word in plain):
        return None
    return " ".join(word for word, key in zip(words, plain) if not _aside(key))


def _aside(key: str) -> bool:
    return key in _SMALL or key.startswith(_ASIDE) or bool(_ASIDE_WHOLE.fullmatch(key))


def _runs(words: Sequence[str]) -> List[Tuple[int, List[str]]]:
    """Слова места, что стоят подряд: «Нижний Новгород», — и где они начались. Место пишут с большой буквы (а ею и запрос
    начинается) и после «в»: такие — раньше."""
    runs: List[Tuple[int, List[str]]] = []
    for at, word in enumerate(words):
        if _aside(_plain(word)):
            continue
        if not at or _aside(_plain(words[at - 1])):
            runs.append((at, []))
        runs[-1][1].append(word)
    return sorted(runs, key=lambda run: (not any(word[0].isupper() for word in run[1][run[0] == 0:]),
                                         not run[0] or _plain(words[run[0] - 1]) not in ("в", "во", "на")))


def _names(query: str) -> List[Tuple[str, Tuple[str, ...]]]:
    """Как в запросе могли назвать место — и что стояло рядом, если это лишь часть; вероятнее — раньше. Пишет запрос модель, и
    рядом с местом бывает что угодно: 1.01.2027 на «погода в Архызе 2 января 2027 мороз ночная температура» искали город
    «Архызе ночная», и колонка ответила «поиск вернул пусто»."""
    whole = asked(query)
    if not whole:
        return []
    names: Dict[str, Tuple[str, ...]] = {}
    for _at, said in _runs(_WORD.findall(_REGION.sub(" ", _HOLIDAY.sub(" ", query)))):
        proper = [word for word in said if word[0].isupper()] or said
        names.setdefault(" ".join(said), ())
        for part in (" ".join(proper), proper[0], proper[-1]):
            if not _DESCRIBES.search(part):
                names.setdefault(part, tuple(word for word in proper if word not in part.split()))
    return list((names or {whole: ()}).items())[:TRIES]


def rows(query: str, fetch: Fetch, home: str) -> List[Dict[str, str]]:
    """Прогноз строкой выдачи поиска: сейчас, сегодня и завтра по часам и неделя. Места такого нет — пусто."""
    names = _names(query) or [(home, ())]
    found = next(filter(None, (_place(name, fetch, beside) for name, beside in names)), None)
    if found is None:
        return []
    data = fetch(FORECAST_URL + urlencode({
        "latitude": found["latitude"], "longitude": found["longitude"], "timezone": "auto", "forecast_days": DAYS,
        "wind_speed_unit": "ms", "current": "temperature_2m,apparent_temperature,weather_code,wind_speed_10m",
        "hourly": "temperature_2m,weather_code",
        "daily": "weather_code,temperature_2m_min,temperature_2m_max,precipitation_probability_max,wind_speed_10m_max,"
                 "sunrise,sunset"}))
    abroad = found.get("country") if found.get("country") not in _NEAR or not found.get("admin1") else None
    where = ", ".join(dict.fromkeys(filter(None, (found["name"], found.get("admin1"), abroad))))
    return [{"title": f"Прогноз погоды: {where}", "body": _told(data), "url": "https://open-meteo.com/"}]


def _place(name: str, fetch: Fetch, beside: Sequence[str] = ()) -> Optional[Mapping[str, Any]]:
    """Самое людное место с этим именем: Москва — та, что в России, а не в Айдахо. Свой городок ближе чужого города:
    Луга — под Петербургом, хотя в Сенегале больше. ``name`` — часть названного: ``beside`` рядом — страна или край этого
    места («Тбилиси Грузия»), или имя такое одно («Романтик Архыз»); иначе «Розы Хутор» нашли бы посёлком под Челябинском."""
    found: List[Mapping[str, Any]] = []
    for spelled in _spellings(name):
        answer = fetch(PLACES_URL + urlencode({"name": spelled, "count": 10, "language": "ru"}))
        found += [row for row in answer.get("results") or () if _plain(row.get("name")) == _plain(spelled)]
        if any(_people(row) >= A_CITY for row in found):
            break
    if beside:
        found = [row for row in found if _lies_in(row, beside)] or (found if len(found) == 1 else [])
    return max(found, key=_people, default=None)


def _lies_in(row: Mapping[str, Any], names: Sequence[str]) -> bool:
    """В той ли стране или области место. Сверяем начало слова: «Грузии» — Грузия, «Черкесия» — и с одной «с»."""
    where = _WORD.findall(_plain(f"{row.get('country')} {row.get('admin1')}"))
    return any(word.startswith(_plain(name)[:4]) for name in names for word in where)


def _people(row: Mapping[str, Any]) -> int:
    famed = _FAMED.get(_plain(row.get("name")), "?") == row.get("admin1")
    return (row.get("population") or 1) * (10 if row.get("country") == "Россия" else 1) * (10 if famed else 1)


def _spellings(name: str) -> List[str]:
    """Как место может зваться в словаре: «Нижнем Новгороде» — «Нижний Новгород», «Ростове-на-Дону» — «Ростов-на-Дону»."""
    *before, last = name.split() or [""]
    head = "".join(f"{_adjective(word)} " for word in before)
    noun, tail = (last, "") if "-на-" not in last else (last[:last.index("-на-")], last[last.index("-на-"):])
    ends = next(((end, ways) for end, ways in _NOUN_ENDS if noun.lower().endswith(end)), ("", ("",)))
    stem = noun[:len(noun) - len(ends[0])].replace("ске-", "ск-")  # «Петропавловске-Камчатском»
    spelled = list(dict.fromkeys([*(f"{head}{stem}{way}{tail}" for way in ends[1]), name]))
    known = next((_KNOWN_AS[_plain(one)] for one in spelled if _plain(one) in _KNOWN_AS), None)
    return [known] if known else spelled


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
                f"{_sky(daily['weather_code'][index])}, {_chance(daily['precipitation_probability_max'][index])}"
                f"ветер до {daily['wind_speed_10m_max'][index]:.0f} м/с")
        if index < 2:  # сегодня и завтра — ещё и по часам, что впереди
            hours = [(hour, *at[moment]) for hour, moment in ((hour, f"{day}T{hour:02d}:00") for hour in HOURS)
                     if moment in at and moment > now["time"]]
            line += "".join(f"; в {hour}:00 {_warmth(warmth)}, {_sky(code)}" for hour, warmth, code in hours)
            line += f"; восход {daily['sunrise'][index][-5:]}, закат {daily['sunset'][index][-5:]}"
        lines.append(line + ".")
    return "\n".join(lines)


def _warmth(value: float) -> str:
    """«минус 2», «0», «плюс 5». Знак словом: «от −2 до −1» модель прочла вслух как «от двух до минус одного»."""
    whole = round(value)
    return f"{'минус' if whole < 0 else 'плюс'} {abs(whole)}" if whole else "0"


def _chance(percent: Optional[float]) -> str:
    """«осадки вероятны (60 %), »; прогноз вероятности не дал — пусто."""
    if percent is None:
        return ""
    return f"{next(words for below, words in _CHANCES if percent < below)} ({percent:.0f} %), "


def _sky(code: Any) -> str:
    return _SKY.get(int(code), "облачно")


__all__ = ["DAYS", "FORECAST_URL", "Fetch", "PLACES_URL", "asked", "rows"]
