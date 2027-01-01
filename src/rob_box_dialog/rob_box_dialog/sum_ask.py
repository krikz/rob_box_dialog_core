"""«Сколько будет семью восемь?» — считает код, без модели (ADR-0148).

Живой робот 1.01.2027 ответил на это: «Семьдесят восемь умножить на восемь — шестьсот двадцать четыре». Модель приняла «семью»
за «семьдесят», а спрашивают это дети за уроками, и проверить ответ им нечем.

Вопрос — вся реплика: числа словами или цифрами и действия между ними. «Дважды два», «сто минус тридцать семь», «раздели двадцать
на три», «15 процентов от двух тысяч». Осталось слово, которого здесь нет, — вопрос не отсюда, и отвечает модель. Чистый модуль.
"""

from __future__ import annotations

import re
from fractions import Fraction
from typing import FrozenSet, List, Mapping, NamedTuple, Optional, Sequence, Tuple, Union

from rob_box_dialog import phrases
from rob_box_dialog.plan.repeats import NUMERAL_GENITIVE, NUMERAL_WORDS
from rob_box_dialog.when import plural, spelled

_TOKEN = re.compile(r"\d+(?:[.,]\d+)?|[а-яa-z]+|[+\-−–*×·/:÷%=]")
#: «10:30», «24/7», «8-800-555-35-35», «3х4» — время, сутки, телефон и размер; примером это делает только прямой вопрос.
_NOT_A_SUM = re.compile(r"\d[-−–:/xх]\d")
#: Слова вокруг вопроса: в его начале и в конце.
_AROUND: FrozenSet[str] = frozenset(
    "а ну и так же вот это что то если слушай скажи скажите подскажи подскажите ответь знаешь знаете можешь можете "
    "пожалуйста интересно быстро лучше теперь сейчас мне нам ка пример".split())
#: О счёте спросили прямо: тогда и «семь на восемь», и «три по пять» — умножить.
_ASKED: FrozenSet[str] = frozenset(
    "сколько будет чему равно равен равняется получится посчитай посчитайте сосчитай вычисли реши решите".split())
_HUNDREDS = "сто двести триста четыреста пятьсот шестьсот семьсот восемьсот девятьсот".split()
_HUNDREDS_OF = "двухсот трехсот четырехсот пятисот шестисот семисот восьмисот девятисот".split()
_NUMBERS: Mapping[str, Union[int, Fraction]] = {
    **NUMERAL_GENITIVE, **NUMERAL_WORDS, "нуль": 0, "нуля": 0, "нулю": 0, "одну": 1, "одному": 1, "двум": 2, "трем": 3,
    "четырем": 4, "полтора": Fraction(3, 2), "полторы": Fraction(3, 2),
    **{word: 100 * count for count, word in enumerate(_HUNDREDS, 1)},
    **{word: 100 * count for count, word in enumerate(_HUNDREDS_OF, 2)}}
#: Косвенные падежи: «вычти из ста двадцать» — это сто и двадцать, а не сто двадцать.
_OBLIQUE: FrozenSet[str] = frozenset((*NUMERAL_GENITIVE, "нуля", "нулю", "одному", "двум", "трем", "четырем", *_HUNDREDS_OF))
_GROUPS: Mapping[str, int] = {
    **dict.fromkeys(("тысяча", "тысячи", "тысяч", "тысячу", "тысяче"), 1000),
    **dict.fromkeys(("миллион", "миллиона", "миллионов", "миллиону"), 10 ** 6),
    **dict.fromkeys(("миллиард", "миллиарда", "миллиардов", "миллиарду"), 10 ** 9)}
#: Таблица умножения: «семью восемь».
_TIMES: Mapping[str, int] = {
    "единожды": 1, "одиножды": 1, "дважды": 2, "трижды": 3, "четырежды": 4, "пятью": 5, "шестью": 6, "семью": 7,
    "восемью": 8, "восьмью": 8, "девятью": 9, "десятью": 10}
_TIMES_SAY: Mapping[int, str] = {count: word for word, count in reversed(tuple(_TIMES.items()))}
#: Действие между числами. Длинное — раньше: «умножить на» — не просто «на».
_BETWEEN: Tuple[Tuple[Tuple[str, ...], str], ...] = (
    *(((verb, "на"), "*") for verb in ("умножить", "умножь", "умноженное", "помножить", "помножь", "помноженное")),
    *(((verb, "на"), "/") for verb in ("разделить", "раздели", "разделенное", "делить", "деленное", "поделить", "подели")),
    *(((sign,), "+") for sign in ("плюс", "+", "прибавить", "прибавь", "добавить", "добавь")),
    *(((sign,), "-") for sign in ("минус", "-", "−", "–", "отнять", "отними", "вычесть", "вычти")),
    *(((sign,), "*") for sign in ("*", "×", "·", "x", "х")), *(((sign,), "/") for sign in ("/", ":", "÷")),
    (("раз", "по"), "*"), (("раза", "по"), "*"), (("по",), "*"), (("на",), "*"))
#: Просьба с действием впереди: «раздели сто на четыре», «прибавь к пяти три». Действие и чем связаны числа.
_FIRST: Mapping[str, Tuple[str, Tuple[str, ...]]] = {
    **dict.fromkeys(("умножь", "умножьте", "умножить", "помножь", "помножить", "перемножь", "перемножьте"), ("*", ("на", "и"))),
    **dict.fromkeys(("раздели", "разделите", "разделить", "подели", "поделите", "поделить"), ("/", ("на",))),
    **dict.fromkeys(("сложи", "сложите", "сложить"), ("+", ("и", "с"))),
    **dict.fromkeys(("прибавь", "прибавьте", "прибавить"), ("+", ("к",))),
    **dict.fromkeys(("отними", "отнимите", "отнять", "вычти", "вычтите", "вычесть"), ("-", ("от", "из")))}
_POWERS: Mapping[str, int] = {"квадрате": 2, "кубе": 3}
_TOLD: Mapping[str, str] = {"+": "плюс", "-": "минус", "*": "умножить на", "/": "разделить на"}
_SIGNS: Mapping[str, str] = {"+": "+", "-": "−", "*": "×", "/": "÷"}
_SIZES: Tuple[Tuple[int, str, str, str], ...] = (
    (10 ** 9, "миллиард", "миллиарда", "миллиардов"), (10 ** 6, "миллион", "миллиона", "миллионов"),
    (1000, "тысяча", "тысячи", "тысяч"))
#: Больше не считаем: вслух это уже не число, а шум. И столько действий подряд.
MOST, STEPS = 10 ** 12, 6


class Sum(NamedTuple):
    """Пример: числа, действия между ними и как сказали первое действие, если словом из таблицы умножения."""

    numbers: Tuple[Fraction, ...]
    signs: str
    times: str = ""


def asked(text: str) -> Optional[Sum]:
    """Пример, если в реплике только он; иначе — ``None``."""
    said = (text or "").lower().replace("ё", "е")
    words = _TOKEN.findall(said)
    plain = not _ASKED.isdisjoint(words) or words[-1:] == ["="]
    if not plain and _NOT_A_SUM.search(said):
        return None
    words = _bare(words)
    return _table(words) or plain and _pair(words) or _verb_first(words) or _special(words) or _row(words, plain)


def _bare(words: List[str]) -> List[str]:
    """Пример без слов вокруг него: «а скажи, сколько будет …, пожалуйста»."""
    while words and words[0] in _AROUND | _ASKED:
        del words[0]
    while words and words[-1] in _AROUND | _ASKED | {"="}:
        del words[-1]
    return words[1:] if words and words[0] in ("из", "от", "к") else words  # «из ста вычесть двадцать»


def answer(text: str, digits: bool = False) -> str:
    """Ответ вслух или, ``digits``, буквами чата; не пример или вслух такое не сказать — пусто."""
    task = asked(text)
    if task is None:
        return ""
    try:
        value = _count(task)
    except ZeroDivisionError:
        return phrases.text("sum.by_zero")
    if abs(value) >= MOST or any(abs(number) >= MOST for number in task.numbers):
        return ""
    if digits:
        told = "".join(f"{_digits(number)} {_SIGNS.get(sign, '')} " for number, sign in zip(task.numbers, f"{task.signs} "))
        sign = "=" if (value * 100).denominator == 1 else "≈"
        return phrases.text("sum.written", told=told.strip(), sign=sign, value=_digits(value))
    result = _result(task, value)
    if not result or len(task.signs) != 1:
        return result and phrases.text("sum.total", value=result)
    first, second = (_said(number) for number in task.numbers)
    if task.signs in "*/":  # «умножить на тысячу»
        second = re.sub(r"^тысяча", "тысячу", second.replace("одна тысяча", "одну тысячу"))
    told = f"{task.times} {second}" if task.times else f"{first} {_TOLD[task.signs]} {second}"
    return phrases.text("sum.is", told=told[:1].upper() + told[1:], value=result)


# ------------------------------------------------------------------ слова → пример


def _number_at(words: Sequence[str], at: int) -> Tuple[Optional[Fraction], int]:
    """Число со слова ``at`` и сколько слов заняло: «сто двадцать пять», «две тысячи триста», «полторы тысячи», «2,5»."""
    start, total, size = at, Fraction(0), 10 ** 12
    while True:
        part, used = _part_at(words, at)
        group = _GROUPS.get(words[at + used], 0) if at + used < len(words) else 0
        if not 0 < group < size:
            break
        total, size, at = total + (1 if part is None else part) * group, group, at + used + 1
    at += used
    return (total + (part or 0), at - start) if at > start else (None, 0)


def _part_at(words: Sequence[str], at: int) -> Tuple[Optional[Fraction], int]:
    """Число до тысячи словами или любое цифрами; «с половиной» — его же хвост."""
    part, used, room, oblique = Fraction(0), 0, 1000, False
    if at < len(words) and words[at][0].isdigit():
        part, used, room = Fraction(words[at].replace(",", ".")), 1, 0
    for word in words[at + used:]:
        value = _NUMBERS.get(word, room)
        if value >= room or used and (not value or (word in _OBLIQUE) != oblique):
            break
        part, used, oblique = part + value, used + 1, word in _OBLIQUE
        room = 100 if value >= 100 else 10 if value >= 20 else 0
    if used and tuple(words[at + used:at + used + 2]) == ("с", "половиной"):
        part, used = part + Fraction(1, 2), used + 2
    return (part, used) if used else (None, 0)


def _row(words: Sequence[str], plain: bool) -> Optional[Sum]:
    """Числа и действия между ними: «сто минус тридцать семь». ``plain`` — спросили прямо: «семь на восемь» — умножить."""
    minus = bool(words) and words[0] in ("минус", "-", "−")
    numbers: List[Fraction] = []
    signs, at = "", int(minus)
    while True:
        number, used = _number_at(words, at)
        if number is None:
            return None
        numbers.append(-number if minus and not numbers else number)
        at += used
        if at == len(words):
            return Sum(tuple(numbers), signs) if signs and len(signs) <= STEPS else None
        sign, used = next(((sign, len(said)) for said, sign in _BETWEEN if tuple(words[at:at + len(said)]) == said), ("", 0))
        if not sign or words[at] in ("на", "по") and not plain:
            return None
        signs, at = signs + sign, at + used


def _table(words: Sequence[str]) -> Optional[Sum]:
    """«Семью восемь», «дважды два»."""
    number, used = _number_at(words, 1) if words and words[0] in _TIMES else (None, 0)
    return Sum((Fraction(_TIMES[words[0]]), number), "*", words[0]) if number is not None and used + 1 == len(words) else None


def _pair(words: Sequence[str]) -> Optional[Sum]:
    """«Сколько будет 9 9» — так «девятью девять» пишет распознавание Яндекса (колонка, проба 01.01.2027)."""
    first, used = _number_at(words, 0)
    second, more = _number_at(words, used)
    if first not in _TIMES_SAY or second not in _TIMES_SAY or used + more != len(words):
        return None
    return Sum((first, second), "*", _TIMES_SAY[int(first)])


def _verb_first(words: Sequence[str]) -> Optional[Sum]:
    """«Раздели сто на четыре», «прибавь к пяти три», «отними от десяти три»."""
    sign, links = _FIRST.get(words[0], ("", ())) if words else ("", ())
    at, first = 1, None
    if not sign or len(words) < 2:
        return None
    if words[1] in links and sign in "+-":  # «к пяти прибавь» — число, к которому прибавляют, впереди
        number, used = _number_at(words, 2)
        other, more = _number_at(words, 2 + used)
        at, first, second = 2 + used + more, number, other
    else:
        number, used = _number_at(words, at)
        at += used
        if at >= len(words) or words[at] not in links:
            return None
        other, more = _number_at(words, at + 1)
        at += 1 + more
        first, second = (other, number) if sign == "-" else (number, other)
    return Sum((first, second), sign) if first is not None and second is not None and at == len(words) else None


def _special(words: Sequence[str]) -> Optional[Sum]:
    """«Пять в квадрате» и «пятнадцать процентов от двух тысяч»."""
    number, used = _number_at(words, 0)
    rest = words[used:]
    if number is None:
        return None
    if len(rest) == 2 and rest[0] == "в" and rest[1] in _POWERS:
        return Sum((number,) * _POWERS[rest[1]], "*" * (_POWERS[rest[1]] - 1))
    if len(rest) > 2 and (rest[0] == "%" or rest[0].startswith("процент")) and rest[1] in ("от", "из"):
        whole, more = _number_at(rest, 2)
        return Sum((whole, number, Fraction(100)), "*/") if whole is not None and more + 2 == len(rest) else None
    return None


# ------------------------------------------------------------------ пример → слова


def _count(task: Sum) -> Fraction:
    """Сначала умножить и разделить, потом сложить и отнять — как в школе."""
    parts = [task.numbers[0]]
    for sign, number in zip(task.signs, task.numbers[1:]):
        if sign == "*":
            parts[-1] *= number
        elif sign == "/":
            parts[-1] /= number
        else:
            parts.append(number if sign == "+" else -number)
    return sum(parts, Fraction(0))


def _result(task: Sum, value: Fraction) -> str:
    """Ответ словами. Целое на целое нацело не делится — с остатком, как в школе: «шесть, и два в остатке»."""
    whole = value.denominator == 1
    if task.signs == "/" and not whole and value > 1 and value.denominator != 2 and all(
            number.denominator == 1 for number in task.numbers):
        quotient, rest = divmod(*(int(number) for number in task.numbers))
        return f"{_integer(quotient)}, и {_integer(rest)} в остатке"
    return _said(value)


def _said(value: Fraction) -> str:
    """Число словами; дробь длиннее сотых вслух не говорим — пусто."""
    if value < 0:
        rest = _said(-value)
        return rest and f"минус {rest}"
    whole, part = divmod(value, 1)
    if not part:
        return _integer(int(whole))
    if part == Fraction(1, 2):
        return {0: "половина", 1: "полтора"}.get(int(whole), f"{_integer(int(whole))} с половиной")
    for size, one, many in ((10, "десятая", "десятых"), (100, "сотая", "сотых")):
        if (part * size).denominator == 1:
            count = int(part * size)
            return (f"{_integer(int(whole), True)} {plural(int(whole), 'целая', 'целых', 'целых')} "
                    f"{_integer(count, True)} {plural(count, one, many, many)}")
    return ""


def _integer(number: int, feminine: bool = False) -> str:
    """Целое словами: «тысяча двести пять»; ``feminine`` — «одна», «две»."""
    said: List[str] = []
    for size, *names in _SIZES:
        many, number = divmod(number, size)
        said += [] if not many else names[:1] if many == 1 else [_triad(many, size == 1000), plural(many, *names)]
    return " ".join([*said, *([_triad(number, feminine)] if number or not said else [])])


def _triad(number: int, feminine: bool) -> str:
    hundreds, rest = divmod(number, 100)
    ones = ("одна", "две") if feminine else ("один", "два")
    return " ".join([_HUNDREDS[hundreds - 1]] * bool(hundreds) + [spelled(rest, *ones)] * bool(rest or not hundreds))


def _digits(value: Fraction) -> str:
    """«1 250», «7,5», «−3»; дробь — до сотых."""
    shown = f"{float(abs(value)):,.2f}".rstrip("0").rstrip(".") if value.denominator > 1 else f"{int(abs(value)):,}"
    return "−" * (value < 0) + shown.replace(",", " ").replace(".", ",")


__all__ = ["Sum", "answer", "asked"]
