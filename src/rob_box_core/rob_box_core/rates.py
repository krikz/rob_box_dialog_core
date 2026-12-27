"""Курсы валют и криптовалют — от Банка России и CoinGecko, а не из выдачи поиска.

27.12.2026 на «сколько стоит биткоин» колонка сказала «семьдесят шесть тысяч восемьсот долларов», а стоил он сорок девять:
поиск отдал ноябрьскую страницу. Так же и доллар: 82,75 вместо 81,90. Чистый модуль: сеть даёт тот, кто зовёт
(:data:`Fetch`).
"""

from __future__ import annotations

import json
import re
from typing import Callable, Dict, List, NamedTuple, Tuple
from xml.etree import ElementTree

#: Адрес → байты ответа; не вышло — исключение.
Fetch = Callable[[str], bytes]

BANK_URL = "https://www.cbr.ru/scripts/XML_daily.asp"
COINS_URL = "https://api.coingecko.com/api/v3/simple/price?ids=bitcoin,ethereum&vs_currencies=usd,rub"


class Money(NamedTuple):
    """Деньги: каким словом о них спрашивают (выражение), код в источнике и имя для ответа."""

    word: str
    code: str
    name: str


#: Первые три говорим всегда: спросят «а евро?» — ответ уже перед моделью.
MONEY: Tuple[Money, ...] = (
    Money(r"доллар\w*|бакс\w*|usd", "USD", "доллар США"), Money(r"евро|eur", "EUR", "евро"),
    Money(r"юан\w+|cny", "CNY", "юань"), Money(r"фунт\w*|gbp", "GBP", "фунт стерлингов"),
    Money(r"[ий]ен\w?|jpy", "JPY", "иена"), Money(r"франк\w*|chf", "CHF", "швейцарский франк"),
    Money(r"лир\w?|try", "TRY", "турецкая лира"), Money(r"тенге|kzt", "KZT", "тенге"),
    Money(r"белорус\w+|byn", "BYN", "белорусский рубль"), Money(r"гривн\w+|гривен|uah", "UAH", "гривна"),
    Money(r"дирхам\w*|aed", "AED", "дирхам ОАЭ"), Money(r"лари|gel", "GEL", "лари"), Money(r"драм\w?|amd", "AMD", "драм"),
    Money(r"вон\w?|krw", "KRW", "вона"))
COINS: Tuple[Money, ...] = (
    Money(r"битко[ий]н\w*|битк[аиоу]\w?|bitcoin|btc", "bitcoin", "биткоин"),
    Money(r"эфир\w*|ethereum|eth", "ethereum", "эфириум"))
ALWAYS = 3

_WORD = re.compile(r"[a-zа-яё]+|\d+", re.IGNORECASE)
_RATE, _ALL_MONEY, _ALL_COINS = "курс", "валют", "крипт"
#: «Сколько стоит доллар» — тоже о курсе; «почём лира» — может быть и о музыке.
_PRICE = ("стоит", "стоят", "цен", "почем", "рубл")
#: С этими словами вопрос — всё ещё о сегодняшнем курсе. Любое другое («прогноз», «Сбербанк», «айфон») — о другом.
_AROUND = re.compile(
    r"курс\w*|валют\w*|крипт\w*|сто[ия]т|цен[аыу]|почем|рубл\w*|скольк\w*|како\w*|сегодня|сейчас|теперь|текущ\w*|официальн\w*|"
    r"актуальн\w*|точн\w*|цб|рф|центробанк\w*|центральн\w*|банк\w*|росси\w*|сша|американск\w*|rub|к|в|на|по|за|и|от|из|один\w*|одного|одном|1|"
    r"\d{1,2}|январ\w|феврал\w|март\w?|апрел\w|ма[йя]|июн\w|июл\w|август\w?|сентябр\w|октябр\w|ноябр\w|декабр\w|год\w?")


def asked(query: str, year: int) -> Tuple[Money, ...]:
    """Деньги, курс которых спрашивают сейчас: сначала названные. Не о курсе или о другом времени — пусто."""
    words = [word.lower().replace("ё", "е") for word in _WORD.findall(query or "") if word != str(year)]
    known = "|".join(one.word for one in (*COINS, *MONEY))
    found = _named(COINS, _ALL_COINS, words) or _named(MONEY, _ALL_MONEY, words)
    if not found or not all(_AROUND.fullmatch(word) or re.fullmatch(known, word) for word in words):
        return ()
    begins = (_RATE, _ALL_COINS, *_PRICE) if found[0] in (*COINS, *MONEY[:ALWAYS]) else (_RATE,)
    return found if any(word.startswith(begins) for word in words) else ()


def _named(table: Tuple[Money, ...], whole: str, words: List[str]) -> Tuple[Money, ...]:
    """Названные деньги этой таблицы, а за ними обычные; ``whole`` — начало слова обо всех сразу: «курсы валют»."""
    named = tuple(money for money in table if any(re.fullmatch(money.word, word) for word in words))
    return tuple(dict.fromkeys((*named, *table[:ALWAYS]))) if named or any(word.startswith(whole) for word in words) else ()


def rows(asked_for: Tuple[Money, ...], fetch: Fetch) -> List[Dict[str, str]]:
    """Курсы одной строкой выдачи поиска."""
    if asked_for[0] in COINS:
        prices = json.loads(fetch(COINS_URL).decode("utf-8"))
        told = "; ".join(f"{coin.name} — {_grouped(prices[coin.code]['usd'])} $ ({_grouped(prices[coin.code]['rub'])} ₽)"
                         for coin in asked_for)
        return [{"title": "Криптовалюты сейчас, CoinGecko", "body": told + ".", "url": "https://www.coingecko.com/ru"}]
    page = ElementTree.fromstring(fetch(BANK_URL))
    known = {item.findtext("CharCode"): item for item in page.iter("Valute")}
    told = "; ".join(_official(money, known[money.code]) for money in asked_for if money.code in known)
    return [{"title": f"Официальный курс Банка России на {page.get('Date')}", "body": told + ".",
             "url": "https://www.cbr.ru/currency_base/daily/"}]


def _official(money: Money, item: ElementTree.Element) -> str:
    many, value = item.findtext("Nominal") or "1", float((item.findtext("Value") or "0").replace(",", "."))
    return f"{money.name}{f' за {many}' if many != '1' else ''} — {value:.2f} ₽".replace(".", ",")


def _grouped(value: float) -> str:
    return f"{value:,.0f}".replace(",", " ")


__all__ = ["BANK_URL", "COINS", "COINS_URL", "Fetch", "MONEY", "Money", "asked", "rows"]
