"""Unit-тесты rob_box_mcp_tools.tools.web_search (поиск колонки, перенесён в ядро, ADR-0167 Ш3).

Без сети и без ROS: ddgs подменяется заглушкой (пакета нет), DeepSeek — транспортом.
Покрываем контракт, который использует хост колонки (SearchWebTool + transport=):
ddgs → DeepSeek фолбэк, честное «0 результатов», отказ search_unavailable, и локальный
urllib-транспорт (в ядре нет клиента KIE).
"""

from __future__ import annotations

from types import SimpleNamespace

from rob_box_mcp_tools.tools.web_search import (
    SEARCH_UNAVAILABLE,
    SearchWebTool,
    _urllib_transport,
)


def _log():
    return SimpleNamespace(info=lambda *a, **k: None, warning=lambda *a, **k: None, error=lambda *a, **k: None)


def _node():
    return SimpleNamespace(get_logger=lambda: _log())


def _tool(transport=None, environ=None, ddgs_available=False, ddgs_rows=None):
    tool = SearchWebTool(_node(), transport=transport, environ=environ or {"DEEPSEEK_API_KEY": "sk-test"})
    tool._ddgs_available = ddgs_available
    if ddgs_available:
        tool._ddgs_cls = object
        tool._ddgs_text = lambda *_a, **k: ddgs_rows if ddgs_rows is not None else []
    return tool


def test_deepseek_answers_when_ddgs_absent():
    import json

    seen = {}

    def transport(method, url, headers, body, timeout):
        seen["url"] = url
        assert json.loads(body)["query"] == "рецепт шарлотки"
        return 200, json.dumps({"results": [{"title": "t", "summary": "s", "url": "u"}]}).encode()

    tool = _tool(transport=transport)
    res = tool.execute("рецепт шарлотки", max_results=1)
    assert res.success
    assert res.data["backend"] == "deepseek"
    assert res.data["results"][0]["body"] == "s"


def test_empty_deepseek_is_honest_zero_results():
    import json

    def transport(method, url, headers, body, timeout):
        return 200, json.dumps({"results": []}).encode()

    tool = _tool(transport=transport)
    res = tool.execute("танец утят", max_results=1)
    assert res.success
    assert res.data["results"] == []
    assert res.data["backend"] == "deepseek"


def test_all_backends_down_is_search_unavailable():
    tool = _tool(transport=None, environ={})
    res = tool.execute("рецепт шарлотки", max_results=1)
    assert not res.success
    assert res.data["reason"] == SEARCH_UNAVAILABLE
    assert res.data["status"] == "rejected"


def test_ddgs_answers_first():
    tool = _tool(environ={}, ddgs_available=True, ddgs_rows=[{"title": "t", "body": "b", "href": "h"}])
    res = tool.execute("рецепт шарлотки", max_results=1)
    assert res.success
    assert res.data["backend"] == "ddgs"
    assert res.data["results"][0]["body"] == "b"


def test_rates_are_asked_from_the_bank():
    """27.12.2026: поиск отдал доллар двухмесячной давности, а биткоин — в полтора раза дороже, чем он был."""
    asked: list = []

    def transport(method, url, headers, body, timeout):
        asked.append(url)
        return 200, ('<ValCurs Date="26.12.2026"><Valute><CharCode>USD</CharCode><Nominal>1</Nominal>'
                     "<Value>81,9040</Value></Valute></ValCurs>").encode()

    res = _tool(transport, {}, True, [{"title": "t", "body": "82,75", "href": "h"}]).execute("курс доллара сегодня")
    assert res.data["backend"] == "rates" and "81,90" in res.data["results"][0]["body"] and len(asked) == 1


def _forecast(home, answers):
    """Сеть Open-Meteo: на словарь мест и на прогноз — свои ответы; прочие адреса — провал."""
    import json
    from urllib.parse import parse_qs, urlparse

    from rob_box_core import weather

    def transport(method, url, headers, body, timeout):
        assert method == "GET" and url.startswith((weather.PLACES_URL, weather.FORECAST_URL)), url
        name = parse_qs(urlparse(url).query).get("name")
        answers.append(name[0] if name else "прогноз")
        if name:
            place = {"name": home, "country": "Россия", "population": 10**6, "latitude": 1, "longitude": 1}
            return 200, json.dumps({"results": [place] if name[0] == home else []}).encode()
        now = {"time": "2026-12-27T08:30", "temperature_2m": -1, "apparent_temperature": -4, "weather_code": 45,
               "wind_speed_10m": 1}
        daily = {key: [] for key in ("time", "weather_code", "temperature_2m_min", "temperature_2m_max")}
        return 200, json.dumps({"current": now, "hourly": {"time": [], "temperature_2m": [], "weather_code": []},
                                "daily": daily}).encode()

    return transport


def test_weather_is_asked_from_the_forecast_not_from_the_search():
    """27.12.2026: поиск отдал прогноз на 20 октября, и колонка обещала назавтра плюс одиннадцать."""
    asked: list = []
    tool = _tool(_forecast("Самара", asked), {"HOME_PLACE": "Самара", "DEEPSEEK_API_KEY": "sk"}, True, [{"body": "октябрь"}])
    res = tool.execute("погода завтра")
    assert res.success and res.data["backend"] == "open-meteo" and asked == ["Самара", "прогноз"]
    row, = res.data["results"]
    assert row["title"] == "Прогноз погоды: Самара, Россия" and row["body"].startswith("Сейчас (08:30): −1")


def test_no_such_place_is_an_honest_zero():
    res = _tool(_forecast("Самара", []), {}).execute("погода в Тридевятом царстве")
    assert res.success and res.data["results"] == [] and "вернул 0 результатов" in res.message


def test_silent_forecast_is_a_refusal_not_an_old_forecast():
    def down(*_args):
        raise OSError("сеть")

    tool = _tool(down, {"DEEPSEEK_API_KEY": "sk"}, True, [{"title": "Погода", "body": "20 октября: +11", "href": "h"}])
    for transport in (down, lambda *_args: (503, b"")):
        tool._transport = transport
        res = tool.execute("погода в Москве")
        assert not res.success and res.data["reason"] == SEARCH_UNAVAILABLE and res.data["tried"] == ["open-meteo"]


def test_news_are_read_from_the_feed():
    """27.12.2026: поиск отдал сводку за 9 ноября. Названную тему, которой у лент нет, ищут по-прежнему."""
    from datetime import datetime, timezone
    from email.utils import format_datetime

    asked: list = []
    now = format_datetime(datetime.now(timezone.utc))
    item = f"<item><title>Новость</title><description>О чём</description><pubDate>{now}</pubDate></item>"

    def transport(method, url, headers, body, timeout):
        asked.append((method, url))
        return 200, f"<rss><channel>{item}</channel></rss>".encode()

    tool = _tool(transport, {}, True, [{"title": "t", "body": "из поиска", "href": "h"}])
    res = tool.execute("новости сегодня главное", max_results=3)
    assert res.data["backend"] == "rss" and res.data["results"][0]["body"] == "О чём"
    assert asked == [("GET", "https://www.interfax.ru/rss.asp")]
    assert tool.execute("новости Илона Маска").data["backend"] == "ddgs"


def test_empty_query_rejected():
    tool = _tool(environ={})
    res = tool.execute("   ")
    assert not res.success
    assert res.error == "empty_query"


def test_tool_metadata():
    tool = SearchWebTool(_node(), environ={})
    assert tool.name == "search_web"
    assert not tool.destructive
    params = {p.name for p in tool.parameters}
    assert {"query", "max_results"} <= params


def test_urllib_transport_is_callable():
    assert callable(_urllib_transport)
