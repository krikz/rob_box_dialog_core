"""Курсы: узнать вопрос и валюту, взять сегодняшнее у Банка России или CoinGecko. Сеть — подставная."""

import json

import pytest

from rob_box_core import rates

BANK = """<?xml version="1.0" encoding="windows-1251"?><ValCurs Date="26.12.2026" name="Foreign Currency Market">
<Valute ID="R01235"><CharCode>USD</CharCode><Nominal>1</Nominal><Name>Доллар США</Name><Value>81,9040</Value></Valute>
<Valute ID="R01239"><CharCode>EUR</CharCode><Nominal>1</Nominal><Name>Евро</Name><Value>87,5963</Value></Valute>
<Valute ID="R01335"><CharCode>KZT</CharCode><Nominal>100</Nominal><Name>Тенге</Name><Value>17,8351</Value></Valute>
</ValCurs>""".encode("cp1251")
COINS = json.dumps({"bitcoin": {"usd": 49231, "rub": 4025444}, "ethereum": {"usd": 1577.69, "rub": 129001}}).encode()


@pytest.mark.parametrize("query, first", [
    ("курс доллара к рублю сегодня", "USD"),  # так спрашивала модель 27.12.2026
    ("курс евро к рублю ЦБ РФ сегодня", "EUR"),
    ("курс доллара США 27 декабря 2026", "USD"),
    ("курсы валют", "USD"),
    ("сколько рублей в долларе", "USD"),
    ("курс белорусского рубля", "BYN"),
    ("курс биткоина сейчас в долларах", "bitcoin"),
    ("сколько стоит эфириум", "ethereum"),
    ("курс криптовалют", "bitcoin"),
])
def test_a_question_about_the_rate_today(query, first):
    assert rates.asked(query, 2026)[0].code == first


@pytest.mark.parametrize("query", [
    "", "курс", "курс лекций по физике", "курс доллара в 1998 году", "прогноз курса доллара", "курс доллара Сбербанк",
    "сколько стоит билет на Евровидение", "цена айфона в долларах", "сколько весит фунт", "лира цена", "погода завтра",
])
def test_other_questions_are_searched_as_usual(query):
    assert rates.asked(query, 2026) == ()


def test_named_money_first_then_the_usual_three():
    assert [money.code for money in rates.asked("курс тенге", 2026)] == ["KZT", "USD", "EUR", "CNY"]


def test_official_rate_is_told_with_its_date():
    asked = []

    def fetch(url):
        asked.append(url)
        return BANK

    row, = rates.rows(rates.asked("курс тенге", 2026), fetch)
    assert asked == [rates.BANK_URL] and row["title"] == "Официальный курс Банка России на 26.12.2026"
    assert row["body"] == "тенге за 100 — 17,84 ₽; доллар США — 81,90 ₽; евро — 87,60 ₽."


def test_coins_are_told_in_dollars_and_roubles():
    row, = rates.rows(rates.asked("сколько стоит биткоин", 2026), lambda url: COINS)
    assert row["body"] == "биткоин — 49 231 $ (4 025 444 ₽); эфириум — 1 578 $ (129 001 ₽)."
