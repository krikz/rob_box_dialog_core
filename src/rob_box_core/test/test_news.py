"""Новости: узнать запрос и тему, взять свежее из ленты. Сеть — подставная."""

from datetime import datetime, timedelta, timezone

import pytest

from rob_box_core import news

NOW = datetime(2026, 12, 27, 5, 45, tzinfo=timezone.utc)
GENERAL = news.FEEDS[-1]
RSS = """<?xml version="1.0" encoding="windows-1251"?><rss version="2.0"><channel><title>Интерфакс</title>
<item><title>Аэропорт Перми возобновил работу</title><link>https://i/1</link>
<description><![CDATA[Сняты ограничения на приём &amp; выпуск.]]></description><pubDate>Sun, 27 Dec 2026 08:21:00 +0300</pubDate></item>
<item><title>Что случилось этой ночью: воскресенье, 27 декабря</title><link>https://i/2</link>
<description>Премьера сериала о Гарри Поттере</description><pubDate>Sun, 27 Dec 2026 08:00:00 +0300</pubDate></item>
<item><title>Открыта новая станция метро</title><link>https://i/3</link>
<description></description><pubDate>Sun, 27 Dec 2026 08:30:00 +0300</pubDate></item>
<item><title>Прошлогодний снег</title><link>https://i/4</link>
<description>Старое</description><pubDate>Mon, 09 Nov 2026 15:49:00 +0300</pubDate></item>
</channel></rss>""".encode("cp1251")


@pytest.mark.parametrize("query, topic", [
    ("новости сегодня главное", ()),  # так спрашивала модель 27.12.2026
    ("главные новости России сегодня 27 декабря 2026", ()),
    ("что случилось в мире сегодня", ()),
    ("что нового в мире", ()),
    ("новости спорта сегодня", ("спорт",)),
    ("последние новости хоккея", ("хокке", "нхл", "кхл")),
    ("новости науки и техники", ("наук", "научн", "техник", "технолог")),
])
def test_general_news_and_known_topics_have_a_feed(query, topic):
    assert news.asked(query).words == topic


@pytest.mark.parametrize("query", [
    "", "погода завтра", "новости Москвы", "новости Илона Маска", "что случилось с Титаником", "что нового у Apple",
    "новости хоккея и культуры", "курс доллара сегодня", "лента для ёлки купить",
])
def test_the_rest_is_searched_as_usual(query):
    assert news.asked(query) is None


def test_digest_goes_first_then_the_freshest():
    asked = []

    def fetch(url):
        asked.append(url)
        return RSS

    told = news.rows(GENERAL, fetch, NOW, 5)
    assert asked == [GENERAL.url]
    assert [row["title"] for row in told] == [
        "27.12 08:00, Интерфакс: Что случилось этой ночью: воскресенье, 27 декабря",
        "27.12 08:30, Интерфакс: Открыта новая станция метро",
        "27.12 08:21, Интерфакс: Аэропорт Перми возобновил работу"]  # ноябрьская — не новость
    assert [row["body"] for row in told] == [
        "Премьера сериала о Гарри Поттере", "Открыта новая станция метро", "Сняты ограничения на приём & выпуск."]
    assert told[0]["url"] == "https://i/2" and len(news.rows(GENERAL, fetch, NOW, 2)) == 2


def test_a_feed_that_went_stale_is_a_failure():
    with pytest.raises(ValueError, match="свежего"):
        news.rows(GENERAL, lambda url: RSS, NOW + timedelta(days=10), 5)


def test_every_topic_has_its_own_https_feed():
    assert len({feed.url for feed in news.FEEDS}) == len(news.FEEDS)
    assert all(feed.url.startswith("https://") and feed.source for feed in news.FEEDS)
    assert [feed for feed in news.FEEDS if not feed.words] == [GENERAL]
