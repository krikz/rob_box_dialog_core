"""Когда: слова о времени → срок, час, дни недели или «каждые десять минут», и обратно в слова.

Слова сначала приводятся к одному виду (:class:`Phrase`): «без четверти восемь», «7:45» и «семь сорок пять» — одно и то же,
как бы их ни записало распознавание. Неясное не угадывается: времени в просьбе нет — так и сказано.

Разбор написал Гром для таймеров и будильника колонки (``krikz/rob_box_station``, ``station_when.py``: 53 просьбы, озвученные и
распознанные двумя облаками, 103 разбора из 106 как у исходного текста); здесь он общий для дел робота на потом (``later``) и
умеет ещё «каждые десять минут» и «до шести вечера». Чистый модуль: который час, говорит хозяин.
"""

from __future__ import annotations

import functools
import re
from datetime import date, datetime, time, timedelta
from typing import Iterator, NamedTuple, Optional

UNITS = ("ноль один два три четыре пять шесть семь восемь девять десять одиннадцать двенадцать тринадцать "
         "четырнадцать пятнадцать шестнадцать семнадцать восемнадцать девятнадцать").split()
TENS = "двадцать тридцать сорок пятьдесят шестьдесят семьдесят восемьдесят девяносто".split()


def spelled(number: int, one: str = "один", two: str = "два") -> str:
    """Число до девяноста девяти словами. ``one`` и ``two`` — в нужном роде: «двадцать одну», «две»."""
    tens, units = divmod(number, 10) if number > 19 else (0, number)
    word = {1: one, 2: two}.get(units, UNITS[units])
    return " ".join([TENS[tens - 2]] * bool(tens) + [word] * bool(units or not tens))


def plural(number: int, one: str, few: str, many: str) -> str:
    """Слово при числе: «21 минута», «22 минуты», «25 минут»."""
    last, tens = abs(number) % 10, abs(number) % 100
    return many if 10 < tens < 20 or last > 4 or not last else one if last == 1 else few


MINUTE, HOUR, DAY, WEEK = 60, 3600, 86400, 604800

_HOURS = r"ч(?:ас(?:а|ов|ам|ик|ика|иков)?)?"
_MINUTES = r"мин(?:ут(?:а|у|ы|ку|ки|ок|очку|очек)?)?"
_SECONDS = r"сек(?:унд(?:а|у|ы|ку|очку|очек)?)?"
_UNIT = rf"{_HOURS}|{_MINUTES}|{_SECONDS}|день|дня|дней|недел(?:ю|и|ь)"
_SIZES = {"ч": HOUR, "м": MINUTE, "с": 1, "д": DAY, "н": WEEK}

# ------------------------------------------------------------------ слова в одном виде

_ONES = {word: number for number, word in enumerate(UNITS)}
_ONES.update((word, number) for number, word in enumerate(
    "одного двух трех четырех пяти шести семи восьми девяти десяти одиннадцати двенадцати тринадцати четырнадцати "
    "пятнадцати шестнадцати семнадцати восемнадцати девятнадцати".split(), 1))
_ONES.update({"одну": 1, "одна": 1, "одной": 1, "две": 2, "двум": 2, "трем": 3, "четырем": 4, "пару": 2})
_TENS = {word: 10 * ten for ten, word in enumerate(TENS, 2)}
_TENS.update((word, 10 * ten) for ten, word in enumerate("двадцати тридцати сорока пятидесяти".split(), 2))
_ORDER = ("первого второго третьего четвертого пятого шестого седьмого восьмого девятого десятого одиннадцатого "
          "двенадцатого тринадцатого четырнадцатого пятнадцатого шестнадцатого семнадцатого восемнадцатого "
          "девятнадцатого двадцатого").split()
_ORDINALS = {**{word: number for number, word in enumerate(_ORDER, 1)}, "тридцатого": 30}
_SHARES = {"пол": "0.5", "половина": "0.5", "половину": "0.5", "половине": "0.5", "четверть": "0.25",
           "четверти": "0.25", "полтора": "1.5", "полторы": "1.5", "сто": "100"}
_TOKEN = re.compile(r"\d+[.,]\d(?=\s*(?:ч|мин))|\d+|[^\W\d_]+")
_HALF_OF = re.compile(rf"пол({_HOURS}|{_MINUTES}|{'|'.join(_ORDER[:12])})")


class Word(NamedTuple):
    """Слово просьбы в общем виде и где оно в ней стоит."""

    said: str
    start: int
    end: int


def _words(text: str) -> list:
    """«двадцать пять» — «25», «восьмого» — «#8», «полтора» — «1.5», «ноль пять» — «05», «полчаса» — «0.5 часа»."""
    words: list = []
    tens = zero = False  # прошлое слово — «двадцать», которое ждёт единиц; «ноль» или «0», который ждёт минут
    for token in _TOKEN.finditer(text.lower().replace("ё", "е")):
        said, (start, end) = token[0].replace(",", "."), token.span()
        half = _HALF_OF.fullmatch(said)
        if half:
            words.append(Word("0.5", start, start + 3))
            said, start = half[1], start + 3
        if _and_a_half(words, said, end) or _ordinal_tail(words, said, start, end):
            tens = zero = False
            continue
        _number(words, Word(said, start, end), tens, zero)
        tens, zero = said in _TENS, said in ("ноль", "0") and not zero
    return words


def _number(words: list, word: Word, tens: bool, zero: bool) -> None:
    """Слово — числом; «двадцать» и «пять» — одно число, «ноль» и «пять» — минуты «05»."""
    said = word.said
    number = int(said) if zero and re.fullmatch(r"\d", said) else _ONES.get(said, _ORDINALS.get(said, 10))
    # «без двадцати восемь» — это не двадцать восемь: «двадцати восьми» сказали бы в одном падеже
    apart = len(words) > 1 and words[-2].said == "без" and said in UNITS
    if number < 10 and (zero or tens and number > 0) and not apart:
        start, number = words[-1].start, number + int(words.pop().said)
        put = f"0{number}" if zero else f"#{number}" if said in _ORDINALS else str(number)
        words.append(Word(put, start, word.end))
        return
    put = f"#{_ORDINALS[said]}" if said in _ORDINALS else str(_ONES.get(said, _TENS.get(said, _SHARES.get(said, said))))
    words.append(Word(put, word.start, word.end))


def _ordinal_tail(words: list, said: str, start: int, end: int) -> bool:
    """«25-го» — порядковое."""
    if said not in ("го", "ого") or not words or not words[-1].said.isdigit() or start - words[-1].end > 1:
        return False
    words[-1] = Word(f"#{words[-1].said}", words[-1].start, end)
    return True


def _and_a_half(words: list, said: str, end: int) -> bool:
    """«два с половиной часа», «два часа с половиной», «час с половиной»: полтора и два с половиной — числом."""
    if said != "половиной" or len(words) < 2 or words[-1].said != "с":
        return False
    words.pop()  # «с»
    last = words.pop()
    if last.said.isdigit():
        words.append(Word(f"{last.said}.5", last.start, end))
    elif words and words[-1].said.isdigit():
        words[-1:] = [Word(f"{words[-1].said}.5", words[-1].start, words[-1].end), Word(last.said, last.start, end)]
    else:
        words += [Word("1.5", last.start, last.start), Word(last.said, last.start, end)]
    return True


class Phrase:
    """Просьба: ``text`` — как сказана, ``line`` — она же в общем виде, слова через пробел."""

    def __init__(self, text: str, words: Optional[list] = None) -> None:
        self.text = text
        self.words = _words(text) if words is None else words
        self.line = " ".join(word.said for word in self.words)

    def cut(self, start: int, end: int, put: str = "") -> "Phrase":
        """Она же без слов ``line[start:end]``; ``put`` — что поставить на их место."""
        first = self.line.count(" ", 0, start)
        last = first + self.line.count(" ", start, end) + 1
        mark = [Word(put, self.words[first].start, self.words[first].start)] if put else []
        return Phrase(self.text, self.words[:first] + mark + self.words[last:])

    def spoken(self) -> str:
        """Оставшиеся слова так, как их сказали: с большими буквами и запятыми."""
        parts: list = []
        for word in self.words:
            if parts and not re.search(r"\w", self.text[parts[-1][1]:word.start]):
                parts[-1][1] = word.end
            else:
                parts.append([word.start, word.end])
        return " ".join(self.text[start:end] for start, end in parts)


# ------------------------------------------------------------------ срок: «через полтора часа», «на 10 минут»

#: Что считают, а не который час: «в двух словах», «на пять процентов», «в пятый кабинет».
_COUNTED = ("мин|сек|дн|ден|недел|раз|процент|градус|слов|фраз|предложен|голос|строк|строч|куплет|част|мест|точк|точек|этаж|кабинет"
            "|аудитор|комнат|метр|шаг|рубл|тысяч|балл|сторон|рук")
_NUMBER = r"\d+(?:\.\d+)?"
_PIECE = re.compile(rf"(?:и )?(?:(?P<number>{_NUMBER}) )?(?P<unit>{_UNIT})(?!\S)")
#: Без числа это одна штука: «через час», «на минутку». «Минут» и «часа» без числа не говорят.
_SINGLE = re.compile("час|часик|минут(?:у|ку|очку)|секунд(?:у|очку)|день|неделю")
_MORE = re.compile(rf"(?:и )?(?P<number>\d+)(?!\S)(?! (?:{_COUNTED}))")
#: «минут через 20», «через минут 20», «часа на 2».
_ABOUT = re.compile(r"(?:(?P<link>через|на) )?(?P<unit>часа|часов|минут|секунд|дня|дней) (?:(?P<inner>через|на) )?"
                    r"(?P<number>\d+)(?!\S)")
_LINK = re.compile(r"(?:(?P<link>через|на) )?")


class Span(NamedTuple):
    """Срок в просьбе: сколько секунд, с каким предлогом назван и где стоит."""

    seconds: int
    link: str
    start: int
    end: int


def _length(line: str, at: int) -> tuple:
    """Срок, который начинается с этого места, и где он кончился: «час двадцать», «2 минуты 30 секунд»."""
    total, size, end = 0.0, WEEK + 1, at
    while piece := _PIECE.match(line, at):
        unit = _SIZES[piece["unit"][0]]
        if unit >= size or not (piece["number"] or _SINGLE.fullmatch(piece["unit"])):
            break
        total, size, end = total + float(piece["number"] or 1) * unit, unit, piece.end()
        at = end + 1
    more = _MORE.match(line, at) if size in (HOUR, MINUTE) else None
    if more and int(more["number"]) < 60:  # «час двадцать»
        total, end = total + int(more["number"]) * size / 60, more.end()
    return round(total), end


def spans(line: str) -> Iterator[Span]:
    """Все сроки просьбы, слева направо. С предлогом срок идёт раньше, чем он же без предлога."""
    for word in re.finditer(r"\S+", line):
        start = word.start()
        about, lead = _ABOUT.match(line, start), _LINK.match(line, start)
        if about:
            seconds, end = int(about["number"]) * _SIZES[about["unit"][0]], about.end()
        else:
            seconds, end = _length(line, lead.end())
        if seconds:
            yield Span(seconds, (about and about["inner"]) or lead["link"] or "", start, end)


# ------------------------------------------------------------------ час и день: «завтра в семь», «по будням в 7:30»

_AT = r"(?:(?:часов |часа |часиков )?(?:в|во|на|к|ко) )?"
_HOUR = r"(?P<hour>\d+|час)"
_PART = r"(?: (?P<part>утра|дня|вечера|ночи))"
#: Как называют время, от ясного к неясному: «в 7» последним — за ним может стоять что угодно.
_TIMES = [re.compile(rf"(?<!\S){form}(?!\S)") for form in (
    rf"{_AT}(?P<whole>полдень|полночь)",
    rf"{_AT}без (?P<less>\d+|0\.25)(?: (?:{_MINUTES}))? {_HOUR}(?: (?:{_HOURS}))?{_PART}?",
    rf"{_AT}(?P<past>0\.5|0\.25|\d+ (?:{_MINUTES})) #?(?P<next>\d+){_PART}?",
    rf"{_AT}{_HOUR}(?: (?:{_HOURS}))? (?P<minute>\d\d)(?: (?:{_MINUTES}))?{_PART}?",
    rf"{_AT}{_HOUR} (?:{_HOURS}) (?P<minute>\d) (?:{_MINUTES}){_PART}?",
    rf"{_AT}{_HOUR}(?: (?:{_HOURS}))?{_PART}",
    rf"{_AT}(?P<hour>\d+) (?:{_HOURS})",
    rf"(?:часов |часа |часиков )?(?:в|во|на|к|ко) (?P<hour>\d+)(?! (?:{_COUNTED}|#))",
    r"(?:в|к) (?P<hour>час)",
)]

_WEEKDAY = "(?:понедельника?|вторника?|сред[ауы]|четверга?|пятниц[ауы]|суббот[ауы]|воскресень[ея])"
_WEEKDAYS = "(?:понедельникам|вторникам|средам|четвергам|пятницам|субботам|воскресеньям)"
_MONTHS = "января февраля марта апреля мая июня июля августа сентября октября ноября декабря".split()
_DAILY = "0123456"
_DAYS = re.compile(
    rf"(?<!\S)(?:со? (?P<since>{_WEEKDAY}) по (?P<till>{_WEEKDAY})"
    rf"|(?P<weekly>по {_WEEKDAYS}(?:(?: и| по| и по)? {_WEEKDAYS})*|кажд\w+ {_WEEKDAY}(?:(?: и)? {_WEEKDAY})*)"
    r"|(?P<daily>ежедневно|кажд\w+ день|кажд\w+ (?:утро|вечер|ночь)|по (?:утрам|вечерам|ночам))"
    r"|(?P<work>(?:по|в|кажд\w+) (?:будн|рабоч)\w+(?: день| дни| дням)?)"
    r"|(?P<rest>(?:по|в|кажд\w+) выходн\w+(?: день| дни| дням)?)"
    r"|(?:на )?(?P<near>сегодня|завтра|послезавтра)"
    rf"|(?:в|во|на)(?: эт\w+| ближайш\w+| (?P<next>следующ\w+))? (?P<week>{_WEEKDAY})"
    rf"|(?:на )?#?(?P<number>\d+) (?P<month>{'|'.join(_MONTHS)})"
    r"|(?:на )?(?P<part>утром|днем|вечером|ночью|утро|вечер))(?!\S)")


class Moment(NamedTuple):
    """Когда: местное время первого раза, дни недели повтора («01234» — по будням) и — если сказали «через» — через
    сколько секунд. ``every`` — повтор через столько секунд («каждые десять минут»), ``until`` — до какого времени."""

    at: datetime
    days: str = ""
    after: int = 0
    every: int = 0
    until: Optional[datetime] = None


class _Day(NamedTuple):
    """Что слова говорят о дне: он сам, дни недели повтора, часть суток и через сколько дней такой же."""

    day: Optional[date] = None
    days: str = ""
    part: str = ""
    week: int = 0


def moment(phrase: Phrase, now: datetime, waking: bool = False, free: bool = False) -> tuple:
    """Когда и просьба без этих слов. Времени в ней нет — ``None`` и она сама.

    ``waking`` — просят разбудить: «в семь» — скорее утра. ``free`` — в просьбе есть и свои слова («купить билеты на
    завтра»): тогда день берём, только если он стоит рядом со временем или в самом начале."""
    return _again(phrase, now) or _once(phrase, now, waking, free)


def _once(phrase: Phrase, now: datetime, waking: bool, free: bool) -> tuple:
    """Срок «через …» или час и день, один раз или по дням недели."""
    later = _later(phrase.line)
    named = _named(phrase.line, later)
    if later and not (named and (named.start() < later.start or later.seconds % DAY == 0)):
        return (Moment(now + timedelta(seconds=later.seconds), after=later.seconds),
                phrase.cut(later.start, later.end))
    if not named:
        return None, phrase
    when, rest = _Day(part=named.groupdict().get("part") or ""), phrase.cut(*named.span(), put="@")
    if later and later.seconds % DAY == 0:  # «через два дня в десять утра»
        later = _later(rest.line)
        when, rest = when._replace(day=now.date() + timedelta(seconds=later.seconds)), rest.cut(later.start, later.end)
    while found := next((match for match in _DAYS.finditer(rest.line) if not free or _beside(rest.line, match)), None):
        when, rest = _day_named(when, found, now), rest.cut(*found.span())
    hour, minute = _clock(named)
    hours = _hours(hour, when.part, named)
    when = _till_midnight(when, hours, named)
    at = _first(now, hours, minute, when, waking)
    if when.week and at <= now:  # «в пятницу в семь» в пятницу вечером — о следующей
        at = _first(now, hours, minute, when._replace(day=when.day + timedelta(days=when.week)), waking)
    place = rest.line.split().index("@")
    return Moment(at, when.days), Phrase(rest.text, rest.words[:place] + rest.words[place + 1:])


def _till_midnight(when: _Day, hours: tuple, named: re.Match) -> _Day:
    """Полночь названного дня - когда он кончается: «тридцать первого декабря в полночь»; «31 декабря в 00:00» пишут о том же. «Первого
    января в полночь» говорят о самом празднике, а «5 марта в 00:00» - начало дня."""
    if not when.day or hours != (0,):
        return when
    date_of, by_word = (when.day.month, when.day.day), bool(named.groupdict().get("whole")) or when.part.startswith("ноч")
    ends = date_of == (12, 31) or by_word and date_of != (1, 1)
    return when._replace(day=when.day + timedelta(days=ends))


def _named(line: str, later: Optional[Span]) -> Optional[re.Match]:
    """Где в просьбе назван час; слова срока «через …» — не он."""
    return next((match for form in _TIMES for match in form.finditer(line)
                 if _clock(match) and not (later and match.start() < later.end and later.start < match.end())), None)


def _day_named(when: _Day, found: re.Match, now: datetime) -> _Day:
    """Что добавили слова о дне: «завтра», «в пятницу», «25 декабря», «по будням», «утром»."""
    today, when = now.date(), when._replace(part=when.part or _part_in(found[0]))
    if found["near"]:
        ahead = ("сегодня", "завтра", "послезавтра").index(found["near"])
        # ложась в половине второго, «разбуди завтра в семь» говорят об этом же утре
        return when._replace(day=today + timedelta(days=ahead - (ahead > 0 and now.hour < 4)))
    if found["week"]:
        ahead = (_weekday(found["week"]) - now.weekday()) % 7
        # «в следующую пятницу» в четверг - не завтра, а на той неделе; «в следующий понедельник» - ближайший
        later = 7 if found["next"] and (not ahead or now.weekday() + ahead < 7) else 0
        return when._replace(day=today + timedelta(days=ahead + later), week=7)
    if found["number"]:
        return when._replace(day=_dated(int(found["number"]), _MONTHS.index(found["month"]) + 1, today))
    if found["part"]:
        return when
    return when._replace(days="".join(one for one in _repeats(found) if one in (when.days or _DAILY)))  # «по утрам в будни»


#: Время, у которого есть своё имя: час в нём не назван. На когда поставлено, робот скажет, и час можно поправить.
_BY_NAME = tuple((re.compile(rf"(?<!\w)(?:{words})(?!\w)", re.IGNORECASE), at) for words, at in (
    (r"(?:в|на|под) новый год|нового года|в новогодн\w+ (?:пол)?ночь", "1 января в 00:00"), ("полуночи", "полночь"), ("полудня", "полдень"),
    ("после обеда", "в 15:00"), ("(?:в|к) обеду?|обеда", "в 13:00"), ("перед сном", "в 22:00"), ("ближе к вечеру|под вечер", "вечером"),
    ("на выходных", "в субботу утром"), ("спустя", "через"), ("около|примерно в|где-то в", "в"),
))
#: Час назван и так («в новый год в полночь», «завтра в обед, в час дня»): от имени остаётся только день.
_BY_DAY = tuple((words, {"1 января в 00:00": "1 января", "в субботу утром": "в субботу", "через": at, "в": at, "полночь": at,
                         "полдень": at}.get(at, " ")) for words, at in _BY_NAME)
#: По каким из них просьба - на потом: «в новый год поздравь всех». «Перед сном» и «на выходных» - нет: «расскажи сказку перед сном»
#: просят сейчас.
_PUTS_OFF = re.compile(r"(?<!\w)(?:(?:в|на|под) новый год|в новогодн\w+ (?:пол)?ночь|(?:в|к) обеду?|после обеда)(?!\w)", re.IGNORECASE)


#: День или часть суток без часа: «завтра съезди на кухню», «вечером включи музыку» - на потом, а час робот спросит или возьмёт обычный.
_SOME_DAY = re.compile(r"(?<!\w)(?:после)?завтра(?!\w)|(?<!\w)(?:утром|вечером|ночью)(?!\w)", re.IGNORECASE)
_NEW_YEAR = re.compile(r"(?<!\w)(?:(?:в|на|под) новый год|в новогодн\w+ (?:пол)?ночь)(?!\w)", re.IGNORECASE)


def by_name(text: str, hour: bool = True) -> str:
    """Те же слова, а время с именем - часом: «завтра в обед» - «завтра в 13:00». ``hour`` - нет: он назван и так, и от имени остаётся
    только день (:data:`_BY_DAY`)."""
    for words, at in _BY_NAME if hour else _BY_DAY:
        text = words.sub(at, text)
    return text


#: Слова о дне, которые модель повторяет в самой просьбе.
_DAY_SAID = re.compile(r"(?<!\w)(?:сегодня|(?:после)?завтра|утром|дн[её]м|вечером|ночью)(?!\w)", re.IGNORECASE)


def without_term(text: str, term: str) -> str:
    """Дело без слов срока ``term``: при «завтра в десять» обещание «завтра съезжу на кухню» прозвучало бы «Завтра в десять утра завтра
    съезжу на кухню»."""
    said = _DAY_SAID.findall(term) + [found[0] for words, _ in _BY_NAME for found in words.finditer(term)]
    fresh = text
    for word in said:
        fresh = re.sub(rf"(?<!\w){re.escape(word)}(?!\w)", " ", fresh, flags=re.IGNORECASE)
    return " ".join(fresh.split()).strip(" ,") or text


def names_new_year(text: str) -> bool:
    """«В новый год поздравь всех» - просьба на праздник, а не на сейчас."""
    return bool(_NEW_YEAR.search(text or ""))


def names_day(text: str) -> bool:
    """Назван ли день или часть суток: «завтра», «в пятницу», «31 декабря»."""
    return bool(_DAYS.search(Phrase(text or "").line))


def day_said(text: str) -> str:
    """Слова о дне или части суток: «завтра», «в пятницу», «вечером»; их нет - пусто."""
    found = _DAYS.search(Phrase(text or "").line)
    return found[0] if found else ""


def puts_off(text: str) -> bool:
    """Может ли реплика просить на потом: назван срок, час (:func:`names_time`) или хотя бы день."""
    return names_time(text) or bool(_SOME_DAY.search(text or ""))


@functools.lru_cache(maxsize=256)
def names_moment(text: str) -> bool:
    """Названо ли, когда начать: «через пять минут спой», «в полночь», «каждый час». «Спой на две минуты» и «спой „Вечером на
    лавочке“» - на сейчас."""
    return bool(_PUTS_OFF.search(text or "")) or moment(Phrase(text or ""), _ANY_NOON, free=True)[0] is not None


def only_moment(text: str) -> bool:
    """Срок и ничего больше: «через час», «в семь вечера»."""
    found, rest = moment(Phrase(text or ""), _ANY_NOON, free=True)
    return found is not None and not rest.words


#: На вопрос «есть ли в словах срок» (:func:`names_time`) годится любой момент.
_ANY_NOON = datetime(2026, 12, 23, 12, 0)
#: «каждые десять минут», «каждый час», «раз в полчаса»; «каждый день» — это по дням (:data:`_DAYS`).
_AGAIN = re.compile(r"(?<!\S)(?:кажд\w+|раз в) (?=\S)")
_TILL = re.compile(r"(?<!\S)до(?!\S)")


def _again(phrase: Phrase, now: datetime) -> Optional[tuple]:
    """Повтор через равные промежутки и просьба без этих слов; первый раз — через один такой промежуток."""
    lead = _AGAIN.search(phrase.line)
    seconds, end = _length(phrase.line, lead.end()) if lead else (0, 0)
    if not lead or not seconds or seconds % DAY == 0:
        return None
    until, rest = _until(phrase.cut(lead.start(), end), now)
    return Moment(now + timedelta(seconds=seconds), every=seconds, until=until), rest


def _until(phrase: Phrase, now: datetime) -> tuple:
    """«до шести вечера»: до какого времени повторять, и просьба без этих слов."""
    lead = _TILL.search(phrase.line)
    if not lead:
        return None, phrase
    place = phrase.line.count(" ", 0, lead.start())
    words = [*phrase.words[:place], phrase.words[place]._replace(said="в"), *phrase.words[place + 1:]]
    when, rest = moment(Phrase(phrase.text, words), now, free=True)
    return (when.at, rest) if when else (None, phrase)


@functools.lru_cache(maxsize=256)
def names_time(text: str) -> bool:
    """Назван ли в словах срок или час: «через пять минут», «завтра в семь», «постой десять минут». «Через холл» - нет."""
    phrase = Phrase(text or "")
    if _PUTS_OFF.search(text or "") or any(_is_term(phrase.line, span) for span in spans(phrase.line)):
        return True
    return moment(phrase, _ANY_NOON, free=True)[0] is not None


def _is_term(line: str, span: Span) -> bool:
    """«Который час» и «на день рождения» - не срок: час без числа и предлога, день без числа и «через»."""
    said = line[span.start:span.end]
    if re.search(r"\d", said):
        return True
    return span.link == "через" if said.endswith(("день", "неделю")) else bool(span.link) or not said.startswith("час")


def _later(line: str) -> Optional[Span]:
    """Первое «через» просьбы."""
    return next((span for span in spans(line) if span.link == "через"), None)


def _clock(match: re.Match) -> Optional[tuple]:
    """Час и минута по словам; таких не бывает — ``None``."""
    said = match.groupdict()
    if said.get("whole"):
        return (12 if said["whole"] == "полдень" else 0), 0
    if said.get("next"):  # «половина восьмого», «пять минут восьмого»
        share = said["past"].split()[0]
        hour, minute = int(said["next"]) - 1, round(60 * float(share)) if "." in share else int(share)
        hour = hour or 12
    else:
        hour = 1 if said["hour"] == "час" else int(said["hour"])
        minute = int(said.get("minute") or 0)
        if said.get("less"):  # «без четверти восемь»
            less = round(60 * float(said["less"])) if "." in said["less"] else int(said["less"])
            hour, minute = (hour - 1) or 12, 60 - less
    return (hour, minute) if hour <= 24 and 0 <= minute < 60 else None


def _hours(hour: int, part: str, match: re.Match) -> tuple:
    """Какой это час суток. Неясно, утра или вечера, — оба."""
    said = match.groupdict()
    if not 0 < hour < 13 or said.get("whole") or (said.get("hour") or "").startswith("0"):  # «07:00» пишут об утре
        return (hour % 24,)
    if not part:
        return hour % 12, hour % 12 + 12
    if hour == 12:
        return (12 if part[0] in "уд" else 0,)
    late = part[0] == "в" or part[0] == "д" and hour < 8 or part[0] == "н" and hour > 6
    return (hour + 12 * late,)


def _first(now: datetime, hours: tuple, minute: int, when: _Day, waking: bool) -> datetime:
    """Ближайший такой час. Час неясен — берём тот, о котором так говорят, а не просто ближайший."""
    today, asleep = now.date(), waking and len(hours) > 1 and not (when.day or when.days)
    hours = _likely(hours, when, today, waking)
    options = [datetime.combine(near, time(hour, minute)) for near in _dates(today, when) for hour in hours]
    ahead = [option for option in options if option > now]
    if not ahead:  # «сегодня в два ночи» — это уже завтрашний день; остальное сегодня прошло
        return options[-1] + timedelta(days=hours[-1] < 4)
    if asleep and ahead[0].hour > 15 and ahead[0] - now > timedelta(hours=3):
        return ahead[1]  # в полдень «разбуди в семь» — о завтрашнем утре, а в пять вечера — о сне до семи
    return ahead[0]


def _likely(hours: tuple, when: _Day, today: date, waking: bool) -> tuple:
    """Утра или вечера не сказали, а день назвали: «завтра в семь» — утра, «завтра в три» — дня, «разбуди в двенадцать» — в
    полдень. Дня нет — годятся оба."""
    if len(hours) < 2 or not (when.days or when.day not in (None, today) or waking and not hours[0]):
        return hours
    return hours[:1] if (4 if waking else 7) <= hours[0] < 12 else hours[1:]


def _dates(today: date, when: _Day) -> list:
    """Дни, о которых речь: названный или ближайшие восемь, из них — только дни повтора."""
    if when.day:
        return [when.day]
    near = [today + timedelta(days=ahead) for ahead in range(8)]
    return [day for day in near if not when.days or str(day.weekday()) in when.days]


def _beside(line: str, match: re.Match) -> bool:
    """Слова о дне стоят рядом со временем или начинают просьбу."""
    return not match.start() or line.startswith(" @", match.end()) or line.endswith("@ ", 0, match.start())


_WEEK = "по вт ср че пя су во".split()


def _weekday(word: str) -> int:
    return _WEEK.index(word[:2])


def _repeats(found: re.Match) -> str:
    """По каким дням недели: «с понедельника по пятницу» — «01234»."""
    if found["since"]:
        since, till = _weekday(found["since"]), _weekday(found["till"])
        return "".join(sorted(str(day % 7) for day in range(since, till + 1 + 7 * (till < since))))
    if found["weekly"]:
        named = [word for word in found["weekly"].split() if len(word) > 3 and not word.startswith("кажд")]
        return "".join(sorted({str(_weekday(word)) for word in named}))
    return "01234" if found["work"] else "56" if found["rest"] else _DAILY


def _part_in(words: str) -> str:
    """Часть дня внутри слов о дне: «каждое утро», «завтра», «вечером»."""
    part = re.search(r"\b(?:утр|вечер|ноч)\w*|\bднем\b", words)
    return part[0] if part else ""


def _dated(number: int, month: int, today: date) -> Optional[date]:
    """Ближайшее такое число; тридцатого февраля не бывает — ``None``."""
    for year in (today.year, today.year + 1):
        try:
            day = date(year, month, number)
        except ValueError:
            continue
        if day >= today:
            return day
    return None


# ------------------------------------------------------------------ обратно в слова

_ON_DAY = "в понедельник|во вторник|в среду|в четверг|в пятницу|в субботу|в воскресенье".split("|")
_ON_DAYS = "понедельникам вторникам средам четвергам пятницам субботам воскресеньям".split()
_WEEKDAYS = "понедельник вторник среда четверг пятница суббота воскресенье".split()
_NUMBER_OF = ("первое второе третье четвёртое пятое шестое седьмое восьмое девятое десятое одиннадцатое двенадцатое "
              "тринадцатое четырнадцатое пятнадцатое шестнадцатое семнадцатое восемнадцатое девятнадцатое "
              "двадцатое").split()


#: Единица срока: сколько в ней секунд; «на минуту», «ещё минута», «две минуты», «пять минут».
_FORMS = ((WEEK, "неделю", "неделя", "недели", "недель"), (DAY, "день", "день", "дня", "дней"),
          (HOUR, "час", "час", "часа", "часов"), (MINUTE, "минуту", "минута", "минуты", "минут"),
          (1, "секунду", "секунда", "секунды", "секунд"))


def span_words(seconds: int, left: bool = False) -> str:
    """Срок словами: «десять минут», «полтора часа», «два часа одну минуту». ``left`` — осталось: «одна минута»."""
    if seconds in (HOUR // 2, 3 * HOUR // 2):
        return "полчаса" if seconds < HOUR else "полтора часа"
    said: list = []
    for size, on, alone, few, many in _FORMS:
        number, seconds = divmod(seconds, size)
        she, one = on != alone, alone if left else on
        if number == 1 and not (she and said):  # «через час», а не «через один час»
            said.append(one)
        elif number:
            count = spelled(number, ("одна" if left else "одну") if she else "один", "две" if she else "два")
            said.append(f"{count} {plural(number, one, few, many)}")
    return " ".join(said)


def hour_words(hour: int, minute: int) -> str:
    """«семь утра», «семь тридцать утра», «час дня», «полночь»."""
    if not minute and not hour % 12:
        return "полдень" if hour else "полночь"
    part = "ночи" if hour < 4 else "утра" if hour < 12 else "дня" if hour < 17 else "вечера"
    hour = hour % 12 or 12
    said = "час" if hour == 1 else spelled(hour)
    if minute:
        said += f" ноль {spelled(minute)}" if minute < 10 else f" {spelled(minute)}"
    elif 1 < hour < 5:  # «в три дня» слышится как три дня
        said += " часа"
    return f"{said} {part}"


def every_words(seconds: int) -> str:
    """«каждый час», «каждую минуту», «каждые десять минут», «каждые полчаса»."""
    each = {HOUR: "каждый", MINUTE: "каждую", 1: "каждую"}.get(seconds, "каждые")
    return f"{each} {span_words(seconds)}"


_OF_ONES = ("ноля одного двух трёх четырёх пяти шести семи восьми девяти десяти одиннадцати двенадцати тринадцати "
            "четырнадцати пятнадцати шестнадцати семнадцати восемнадцати девятнадцати").split()
_OF_TENS = "двадцати тридцати сорока пятидесяти".split()


def until_words(hour: int, minute: int) -> str:
    """«до одиннадцати вечера», «до шести тридцати утра», «до полуночи»."""
    if not minute and not hour % 12:
        return "до полудня" if hour else "до полуночи"
    part = hour_words(hour, minute).rsplit(" ", 1)[-1]
    said = "часа" if hour % 12 == 1 else _of(hour % 12 or 12)
    if minute:
        said += f" {'ноля ' if minute < 10 else ''}{_of(minute)}"
    return f"до {said} {part}"


def _of(number: int) -> str:
    """Число до пятидесяти девяти в родительном: «сорока пяти»."""
    if number < 20:
        return _OF_ONES[number]
    tens, units = divmod(number, 10)
    return " ".join([_OF_TENS[tens - 2]] + [_OF_ONES[units]] * bool(units))


def moment_words(moment: Moment, now: datetime) -> str:
    """«завтра в семь утра», «по будням в семь тридцать утра», «через полчаса», «каждые десять минут»."""
    if moment.every:
        return every_words(moment.every)
    if moment.after and moment.after < DAY:
        return f"через {span_words(moment.after)}"
    at, today = moment.at, now.date()
    if (at.month, at.day, at.hour, at.minute) == (1, 1, 0, 0) and not moment.days:
        return "в новогоднюю полночь"
    # два часа ночи после этого вечера — ещё «сегодня в два ночи»: «завтра» поняли бы как следующую ночь; полночь - конец дня
    night = (at.hour, at.minute) == (0, 0) or at.hour < 4 <= now.hour and 0 < (at.date() - today).days < 3
    return f"{days_words(moment.days) or day_words(at.date() - timedelta(days=night), today)} в " + hour_words(
        at.hour, at.minute)


def day_words(day: date, today: date) -> str:
    """«сегодня», «завтра», «в среду», «двадцать пятого декабря»."""
    ahead = (day - today).days
    if 0 <= ahead < 3:
        return ("сегодня", "завтра", "послезавтра")[ahead]
    if 0 < ahead < 7:
        return _ON_DAY[day.weekday()]
    ordinal = _ORDER[day.day - 1] if day.day < 21 else "тридцатого" if day.day == 30 else (
        f"{TENS[day.day // 10 - 2]} {_ORDER[day.day % 10 - 1]}")
    return f"{ordinal} {_MONTHS[day.month - 1]}"


def date_words(day: date) -> str:
    """«суббота, двадцать шестое декабря»."""
    number = _NUMBER_OF[day.day - 1] if day.day < 21 else "тридцатое" if day.day == 30 else (
        f"{TENS[day.day // 10 - 2]} {_NUMBER_OF[day.day % 10 - 1]}")
    return f"{_WEEKDAYS[day.weekday()]}, {number} {_MONTHS[day.month - 1]}"


def days_words(days: str) -> str:
    """«каждый день», «по будням», «по средам и пятницам»; один раз — пусто."""
    whole = {"": "", _DAILY: "каждый день", "01234": "по будням", "56": "по выходным"}.get(days)
    if whole is not None:
        return whole
    names = [_ON_DAYS[int(day)] for day in days]
    return "по " + " и ".join([", ".join(names[:-1])] * bool(names[:-1]) + names[-1:])


__all__ = ["DAY", "HOUR", "MINUTE", "Moment", "Phrase", "Span", "WEEK", "by_name", "date_words", "day_words", "days_words", "every_words",
           "hour_words", "moment", "moment_words", "names_day", "names_moment", "names_new_year", "names_time", "only_moment", "plural", "puts_off", "span_words", "spans",
           "spelled", "until_words", "without_term"]
