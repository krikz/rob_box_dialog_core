"""Поиск в интернете — один на робота и колонку: кого спрашивают, в каком порядке и что считается ответом.

#4026 (марафон 23.10): ``search_web`` трижды ответил «0 результатов», робот сказал «поиск ничего не выдал». ddgs бросает
«No results found.» и когда ничего не нашёл, и когда источник заблокировал запрос: пустая выдача ddgs — не вердикт.
27.12.2026: поиск отдал прогноз на 20 октября, сводку за 9 ноября и биткоин в полтора раза дороже, чем он был, — погоду,
новости и курсы спрашивают у того, кто за них отвечает. Сеть подменена транспортом, ddgs — классом.
"""

from __future__ import annotations

import json
import logging
import threading
from datetime import datetime, timezone
from email.utils import format_datetime
from http.server import BaseHTTPRequestHandler, HTTPServer
from types import SimpleNamespace
from urllib.parse import parse_qs, urlparse

import pytest

from rob_box_core import weather, web_search
from rob_box_core.web_search import SEARCH_UNAVAILABLE, WebSearch

KEY = "sk-test-secret-key-4026"
ROW = {"title": "Борщ", "body": "Свёкла и капуста.", "href": "https://example.org/b"}
PAGE = {"title": "Борщ — рецепт", "url": "https://example.org/r", "snippet": "Коротко.", "summary": "Варить час.",
        "date": "2026-10-27"}


class DDGSException(Exception):
    """Как ``ddgs.exceptions.DDGSException``."""


#: Ровно то, что бросал ddgs в n907/n908 23.10.
NOTHING_FOUND = DDGSException("No results found.")


def ddgs_with(rows=(), error=None, seen=None):
    """Класс вместо DDGS: ``text()`` отдаёт ``rows`` или бросает ``error``."""

    class Engine:
        def __init__(self, timeout):
            (seen if seen is not None else {}).update(timeout=timeout)

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

        def text(self, query, max_results, region, backend):
            if error is not None:
                raise error
            return list(rows)

    return Engine


class Net:
    """Сеть: ``reply`` — ``(status, dict | bytes)``, исключение или функция от адреса; вызовы — в ``calls``."""

    def __init__(self, reply=(200, {"results": [PAGE]})):
        self.reply = reply
        self.calls = []

    def __call__(self, method, url, headers, body, timeout):
        self.calls.append(SimpleNamespace(
            method=method, url=url, headers=dict(headers), body=json.loads(body) if body else None, timeout=timeout,
        ))
        reply = self.reply(url) if callable(self.reply) else self.reply
        if isinstance(reply, Exception):
            raise reply
        status, payload = reply
        return status, payload if isinstance(payload, bytes) else json.dumps(payload).encode()


@pytest.fixture
def search(monkeypatch, caplog):
    """Поиск с подменённой сетью: ``search(ddgs=…, net=…, environ=…)`` → ``(WebSearch, Net)``."""
    caplog.set_level(logging.INFO)

    def build(ddgs=None, net=None, environ=None, clock=lambda: 0.0):
        monkeypatch.setattr(web_search, "_ddgs_class", lambda: ddgs)
        net = net or Net()
        environ = {"DEEPSEEK_API_KEY": KEY} if environ is None else environ
        return WebSearch(logging.getLogger("search"), transport=net, environ=environ, clock=clock), net

    return build


#: Ответ поиска MiniMax: выдача и свой код отказа — HTTP при этом всегда 200.
PLAN = {"organic": [{"title": "Борщ — рецепт", "link": "https://example.org/r", "snippet": "Варить час.", "date": ""},
                    {"title": "Борщ", "link": "https://example.org/b", "snippet": "Свёкла.", "date": "Sep 13, 2026"}],
        "related_searches": [], "base_resp": {"status_code": 0, "status_msg": "success"}}
BOTH_KEYS = {"MINIMAX_API_KEY": KEY, "DEEPSEEK_API_KEY": KEY + "-2"}


def refused(code, words="no"):
    return {"base_resp": {"status_code": code, "status_msg": words}}


def test_minimax_answers_and_nobody_else_is_asked(search, caplog):
    web, net = search(ddgs_with([ROW]), Net((200, PLAN)), BOTH_KEYS)
    answer = web.find("рецепт борща", max_results=1)
    assert answer.success and answer.data["backend"] == "minimax" and not answer.note
    assert answer.data["results"] == [{"title": "Борщ — рецепт", "body": "Варить час.", "url": "https://example.org/r"}]
    call, = net.calls
    assert (call.method, call.url) == ("POST", "https://api.minimax.io/v1/coding_plan/search")
    assert call.headers == {"Authorization": f"Bearer {KEY}", "Content-Type": "application/json"}
    assert call.body == {"q": "рецепт борща"} and call.timeout == web_search.MINIMAX_TIMEOUT_S
    assert "→ 1 results backend=minimax" in caplog.text
    assert web.find("рецепт борща").data["results"][1]["date"] == "Sep 13, 2026"


@pytest.mark.parametrize("reply,why", [
    ((200, refused(1004, "login fail")), "1004 (ключ отвергнут)"), ((200, refused(1008)), "1008 (на балансе пусто)"),
    ((200, refused(2056)), "2056 (лимит подписки)"), ((200, refused(2062)), "2062 (лимит запросов)"),
    ((200, refused(7)), "minimax не дал ответа: 7"),
    ((200, {**PLAN, "organic": []}), "выдача пуста"), ((200, {"base_resp": None}), "в ответе нет organic[]"),
    ((200, []), "ответ не разобрать"), ((502, b"<html>"), "HTTP 502"), (TimeoutError("timed out"), "TimeoutError"),
])
def test_when_minimax_is_silent_deepseek_is_asked(search, caplog, reply, why):
    web, net = search(net=Net(lambda url: (200, {"results": [PAGE]}) if "deepseek" in url else reply),
                      environ=BOTH_KEYS)
    answer = web.find("рецепт борща")
    assert answer.data["backend"] == "deepseek" and answer.data["results"][0]["body"] == "Варить час."
    assert [call.headers["Authorization"] for call in net.calls] == [f"Bearer {KEY}", f"Bearer {KEY}-2"]  # каждому свой
    assert why in caplog.text and "backend=minimax не дал ответа" in caplog.text


def test_deepseek_is_told_what_it_understands(search):
    web, net = search()
    answer = web.find("рецепт борща", max_results=3)
    assert answer.success and answer.data["backend"] == "deepseek"
    assert answer.data["results"] == [
        {"title": "Борщ — рецепт", "body": "Варить час.", "url": "https://example.org/r", "date": "2026-10-27"},
    ]
    call, = net.calls
    assert (call.method, call.url) == ("POST", "https://api.deepseek.com/v1/tools/search")
    assert call.headers == {"Authorization": f"Bearer {KEY}", "Content-Type": "application/json"}
    assert call.body == {"query": "рецепт борща", "count": 3} and call.timeout == web_search.DEEPSEEK_TIMEOUT_S


def test_without_keys_there_is_still_duckduckgo(search, caplog):
    seen: dict = {}
    web, net = search(ddgs_with([ROW], seen=seen), environ={})
    answer = web.find("рецепт борща")
    assert answer.success and answer.data["backend"] == "ddgs" and not answer.note
    assert answer.data["results"] == [{"title": "Борщ", "body": "Свёкла и капуста.", "url": "https://example.org/b"}]
    assert net.calls == [] and seen == {"timeout": web_search.DDGS_TIMEOUT_S}
    assert "→ 1 results backend=ddgs" in caplog.text


def test_everybody_together_fits_the_time_of_a_question():
    """Срок класса ``query`` — 15 с (``rob_box_dialog.knowledge.ACTION_CLASSES``)."""
    assert web_search.MINIMAX_TIMEOUT_S + web_search.DEEPSEEK_TIMEOUT_S + web_search.DDGS_TIMEOUT_S <= 14


@pytest.mark.parametrize("engine,why", [
    (ddgs_with(error=DDGSException("Ratelimit 202")), "DDGSException: Ratelimit 202"),
    (ddgs_with(error=NOTHING_FOUND), "DDGSException: No results found."),
    (ddgs_with([]), "выдача пуста"),
    (ddgs_with([{"title": "t", "body": "", "href": "h"}]), "выдача пуста"),
    (None, "пакет ddgs не установлен"),
])
def test_silent_ddgs_is_not_a_verdict(search, caplog, engine, why):
    web, _ = search(engine, environ={})
    answer = web.find("рецепт борща", max_results=3)
    assert not answer.success and answer.data["reason"] == SEARCH_UNAVAILABLE
    assert f"backend=ddgs не дал ответа: {why}" in caplog.text and "→ 0 results" not in caplog.text


def test_long_query_and_count_are_clipped_and_empty_pages_dropped(search):
    web, net = search(net=Net((200, {"results": [
        {"title": "A", "url": "u1", "snippet": "только сниппет", "summary": ""},
        {"title": "B", "url": "u2", "summary": "слово " * 300},
        {"title": "пусто", "url": "u3", "summary": "", "snippet": ""},
        "не строка",
    ]})))
    rows = web.find("я" * 300, max_results=99).data["results"]
    assert [row["title"] for row in rows] == ["A", "B"] and rows[0]["body"] == "только сниппет"
    assert rows[1]["body"].endswith("...") and len(rows[1]["body"]) <= web_search.SUMMARY_CHARS + 3
    assert len(net.calls[0].body["query"]) == web_search.DEEPSEEK_QUERY_MAX and net.calls[0].body["count"] == 10


def test_only_an_empty_answer_of_deepseek_is_an_honest_zero(search, caplog):
    """07.10: «танец утят» по одной строке не нашёлся — робот сказал «в сети нет». Промах — про эту строку."""
    web, _ = search(ddgs_with([ROW]), Net((200, {"results": []})))
    answer = web.find('"танец маленьких утят" ноты')
    assert answer.success and answer.data["results"] == [] and answer.data["tried"] == ["minimax", "deepseek"]
    assert "вернул 0 результатов" in answer.note and "танец маленьких утят" in answer.note
    assert "не про то, что такого нет в сети" in answer.note and "→ 0 results backend=deepseek" in caplog.text


@pytest.mark.parametrize("reply,environ,why", [
    ((500, {"error": "x"}), None, "deepseek: HTTP 500"),
    ((402, {"error": "Insufficient Balance"}), None, "deepseek: HTTP 402 (на балансе пусто)"),
    ((401, {"error": f"bad key {KEY[:3]}"}), None, "deepseek: HTTP 401 (ключ отвергнут)"),
    ((429, {}), None, "deepseek: HTTP 429 (лимит запросов)"),
    ((200, b"<html>not json</html>"), None, "deepseek: ответ не разобрать"),
    ((200, {"data": []}), None, "deepseek: в ответе нет results[]"),
    (TimeoutError("timed out"), None, "deepseek: TimeoutError: timed out"),
    ((200, {"results": []}), {}, "deepseek: нет ключа DEEPSEEK_API_KEY"),
    ((200, {"results": []}), {"DEEPSEEK_API_KEY": "  "}, "deepseek: нет ключа DEEPSEEK_API_KEY"),
])
def test_nobody_answered_is_a_refusal_never_zero_results(search, caplog, reply, environ, why):
    web, net = search(ddgs_with(error=NOTHING_FOUND), Net(reply), environ)
    answer = web.find("рецепт борща")
    assert not answer.success and answer.data["status"] == "rejected" and answer.data["reason"] == SEARCH_UNAVAILABLE
    assert answer.data["results"] == [] and answer.data["tried"] == ["minimax", "deepseek", "ddgs"]
    assert answer.error.startswith("search_unavailable: minimax: нет ключа MINIMAX_API_KEY") and why in answer.error
    assert answer.error.endswith("ddgs: DDGSException: No results found.")
    assert "это сбой, а не «ничего не найдено»" in answer.note and len(net.calls) == (environ is None)
    assert "→ 0 results" not in caplog.text and KEY not in repr(answer) + caplog.text


def test_empty_query_is_refused_without_asking_anyone(search):
    web, net = search(ddgs_with([ROW]))
    answer = web.find("   ")
    assert not answer.success and answer.data["reason"] == answer.error == "empty_query" and net.calls == []


# ── Погода, новости, курсы ───────────────────────────────────────────────


def forecast(home, asked):
    """Сеть Open-Meteo: на словарь мест и на прогноз — свои ответы; прочие адреса — провал."""
    def reply(url):
        assert url.startswith((weather.PLACES_URL, weather.FORECAST_URL)), url
        name = parse_qs(urlparse(url).query).get("name")
        asked.append(name[0] if name else "прогноз")
        if name:
            place = {"name": home, "country": "Россия", "population": 10**6, "latitude": 1, "longitude": 1}
            return 200, {"results": [place] if name[0] == home else []}
        now = {"time": "2026-12-27T08:30", "temperature_2m": -1, "apparent_temperature": -4, "weather_code": 45,
               "wind_speed_10m": 1}
        daily = {key: [] for key in ("time", "weather_code", "temperature_2m_min", "temperature_2m_max")}
        return 200, {"current": now, "hourly": {"time": [], "temperature_2m": [], "weather_code": []}, "daily": daily}

    return Net(reply)


def test_weather_is_asked_from_the_forecast_and_without_a_place_it_is_the_home_one(search):
    asked: list = []
    web, net = search(ddgs_with([ROW]), forecast("Самара", asked), {"HOME_PLACE": "Самара", "DEEPSEEK_API_KEY": KEY})
    answer = web.find("погода завтра")
    assert answer.success and answer.data["backend"] == "open-meteo" and asked == ["Самара", "прогноз"]
    row, = answer.data["results"]
    assert row["title"] == "Прогноз погоды: Самара, Россия" and row["body"].startswith("Сейчас (08:30): минус 1")
    assert {call.method for call in net.calls} == {"GET"} and not any(KEY in repr(call) for call in net.calls)


def test_no_such_place_is_an_honest_zero(search):
    web, _ = search(net=forecast("Самара", []), environ={})
    answer = web.find("погода в Тридевятом царстве")
    assert answer.success and answer.data["results"] == [] and "вернул 0 результатов" in answer.note


@pytest.mark.parametrize("reply", [OSError("сеть"), (503, b""), (200, b"<html>")])
def test_silent_forecast_is_a_refusal_not_an_old_forecast(search, reply):
    web, _ = search(ddgs_with([{"title": "Погода", "body": "20 октября: +11", "href": "h"}]), Net(reply))
    answer = web.find("погода в Москве")
    assert not answer.success and answer.data["reason"] == SEARCH_UNAVAILABLE
    assert answer.data["tried"] == ["open-meteo"]


def test_rates_are_asked_from_the_bank(search):
    web, net = search(ddgs_with([{"title": "t", "body": "82,75", "href": "h"}]), Net((200, BANK)))
    answer = web.find("курс доллара сегодня")
    assert answer.data["backend"] == "rates" and "81,90" in answer.data["results"][0]["body"] and len(net.calls) == 1


def test_news_are_read_from_the_feed_and_a_named_topic_is_searched(search):
    now = format_datetime(datetime.now(timezone.utc))
    item = f"<item><title>Новость</title><description>О чём</description><pubDate>{now}</pubDate></item>"
    web, net = search(ddgs_with([ROW]), Net((200, f"<rss><channel>{item}</channel></rss>".encode())))
    answer = web.find("новости сегодня главное", max_results=3)
    assert answer.data["backend"] == "rss" and answer.data["results"][0]["body"] == "О чём"
    assert [call.url for call in net.calls] == ["https://www.interfax.ru/rss.asp"]
    net.reply = 503, b""
    assert web.find("новости Илона Маска").data["backend"] == "ddgs"


BANK = ('<ValCurs Date="26.12.2026"><Valute><CharCode>USD</CharCode><Nominal>1</Nominal>'
        "<Value>81,9040</Value></Valute></ValCurs>").encode()


def test_an_answer_is_kept_for_ten_minutes_and_for_three_hours_when_the_source_is_silent(search):
    now = [0.0]
    web, net = search(net=Net((200, BANK)), clock=lambda: now[0])

    def rate():
        return web.find("курс доллара").success, len(net.calls)

    assert [rate(), rate()] == [(True, 1), (True, 1)]  # второй раз — из памяти
    now[0] = web_search.KEEP_S
    assert rate() == (True, 2)
    net.reply = OSError("сеть")
    now[0] += web_search.STALE_S - 1
    assert rate() == (True, 3)  # спросили и не дождались — ответ прежний
    now[0] += 1
    assert rate() == (False, 4)


def test_a_place_is_looked_up_once_and_memory_is_bounded(search):
    asked: list = []
    now = [0.0]
    web, _ = search(net=forecast("Самара", asked), environ={"HOME_PLACE": "Самара"}, clock=lambda: now[0])
    for _ in range(3):
        web.find("погода завтра")
        now[0] += web_search.STALE_S
    assert asked == ["Самара", "прогноз", "прогноз", "прогноз"]
    for number in range(web_search.KEPT_MAX + 5):
        web.find(f"погода в Городе{'а' * number}")
    assert len(web._kept) == web_search.KEPT_MAX


class _EndOfTest(Exception):
    """Паузы больше не будет: выход из вечного цикла."""


def _live(web, now, rounds, between=lambda number: None):
    """Прожить ``rounds`` пауз потока «прогноз дома»; ``between(номер)`` — что случилось к концу паузы."""
    pauses = []

    def pause(seconds):
        if len(pauses) == rounds:
            raise _EndOfTest
        pauses.append(seconds)
        now[0] += seconds
        between(len(pauses))

    with pytest.raises(_EndOfTest):
        web.keep_home_forecast(pause)
    assert pauses == [web_search.HOME_EVERY_S] * rounds


def test_the_home_forecast_is_ready_before_it_is_asked(search):
    """27.12.2026, приступ медленной сети: «какая погода» — тринадцать секунд и отказ. Вопрос сети больше не ждёт."""
    asked: list = []
    now = [0.0]
    web, net = search(net=forecast("Самара", asked), environ={"HOME_PLACE": "Самара"}, clock=lambda: now[0])
    seen = []

    def question(_number):
        before = len(net.calls)
        seen.append((web.find("какая погода").success, web.find("погода в Самаре завтра").success, len(net.calls) - before))

    _live(web, now, rounds=3, between=question)
    assert seen == [(True, True, 0)] * 3
    assert asked == ["Самара", *["прогноз"] * 4]  # место — один раз, прогноз — каждый срок


def test_one_missed_round_is_not_seen_by_the_question(search, caplog):
    now = [0.0]
    good = forecast("Самара", [])
    web, net = search(net=good, environ={"HOME_PLACE": "Самара"}, clock=lambda: now[0])
    answer = good.reply
    seen = []

    def net_falls_then_question(number):
        if number == 1:
            net.reply = OSError("рукопожатие не уложилось в срок")
            return
        now[0] -= web_search.HOME_EVERY_S / 2  # спросили посреди паузы, сеть ещё лежит
        before = len(net.calls)
        seen.append((web.find("какая погода").success, len(net.calls) - before))
        now[0] += web_search.HOME_EVERY_S / 2
        net.reply = answer

    _live(web, now, rounds=2, between=net_falls_then_question)
    assert seen == [(True, 0)] and "рукопожатие не уложилось в срок" in caplog.text


def test_a_silent_source_does_not_stop_the_home_forecast(search, caplog):
    now = [0.0]
    web, net = search(net=Net(OSError("сеть")), environ={}, clock=lambda: now[0])
    _live(web, now, rounds=3)
    assert len(net.calls) == 4 and caplog.text.count("прогноз дома не пришёл: OSError: сеть") == 4


# ── Боевой HTTP ──────────────────────────────────────────────────────────


def test_real_http_against_a_local_server(monkeypatch):
    seen = {}

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):  # noqa: N802 — имя задаёт http.server
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            seen.update(path=self.path, auth=self.headers["Authorization"], body=body)
            payload = json.dumps({"results": [PAGE]}).encode()
            self.send_response(200 if body["query"] == "рецепт борща" else 402)
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

        def log_message(self, *_args):
            pass

    monkeypatch.setattr(web_search, "_ddgs_class", lambda: None)
    server = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    monkeypatch.setattr(web_search, "DEEPSEEK_SEARCH_URL", f"http://127.0.0.1:{server.server_port}/v1/tools/search")
    web = WebSearch(logging.getLogger("search"), environ={"DEEPSEEK_API_KEY": KEY})
    try:
        found, refused = web.find("рецепт борща", max_results=2), web.find("рецепт ухи")
    finally:
        server.shutdown()
        server.server_close()
    assert found.success and found.data["results"][0]["body"] == "Варить час."
    assert seen["path"] == "/v1/tools/search" and seen["auth"] == f"Bearer {KEY}"
    assert "HTTP 402 (на балансе пусто)" in refused.error
    unreachable = web.find("рецепт борща")  # сервер уже закрыт
    assert not unreachable.success and unreachable.data["reason"] == SEARCH_UNAVAILABLE and KEY not in repr(unreachable)
