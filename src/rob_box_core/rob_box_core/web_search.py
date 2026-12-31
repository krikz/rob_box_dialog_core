"""web_search.py — поиск в интернете для свежих данных: один на робота и колонку (issues #1101, #4026).

Погода, новости и курсы — не поиском: выдача отдаёт прогноз, сводки и цены двухмесячной давности, и модель пересказывает
их как сегодняшние. Запрос о них узнают и исполняют ``weather`` (Open-Meteo), ``news`` (ленты) и ``rates`` (Банк России,
CoinGecko); не ответили — честный отказ, а не старое из поиска.

Остальное — по порядку (ADR-0148: кто отвечает и что значит ответ, решает код, а не модель):

1. ``minimax`` — поиск из подписки MiniMax: ``POST /v1/coding_plan/search`` с ключом ``MINIMAX_API_KEY``. Отказ приходит
   с HTTP 200 и кодом в ``base_resp``. Пустая выдача — не вердикт: спрашиваем дальше.
2. ``deepseek`` — ``POST /v1/tools/search`` с ключом ``DEEPSEEK_API_KEY``, деньги — со счёта. Модели отдаётся
   ``summary`` (он написан для модели), ``snippet`` — запасной. Только ответ этого источника — 200 с пустым
   ``results[]`` — честное «0 результатов».
3. ``ddgs`` — DuckDuckGo, без ключа. Ответом считаются только непустые строки. Пустая выдача
   (``DDGSException("No results found.")`` или ``[]``) — не вердикт: ddgs бросает то же самое, когда запрос ничего не
   нашёл и когда источник заблокировал запрос или отдал анти-бот страницу с пустым разбором (n907/n908 23.10). За
   десять дней до 28.12.2026 он с робота не ответил ни разу из тринадцати, поэтому — последним.
4. Промолчали все — отказ ``search_unavailable``: «пусто у одного источника» не выдаётся за «в сети нет».

Кто ответил — в логе (``backend=``) и в ``data.backend``.
"""

from __future__ import annotations

import json
import os
import ssl
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from datetime import datetime, timezone
from functools import lru_cache
from typing import Any, Callable, Dict, List, Mapping, Optional, Tuple

from rob_box_core import news, rates, weather

#: HTTP: (method, url, headers, body, timeout) → (status, body); сеть подвела — исключение.
Transport = Callable[[str, str, Mapping[str, str], Optional[bytes], float], Tuple[int, bytes]]
Rows = List[Dict[str, str]]
#: Источник: имя в логе и в ``data.backend`` — и как его спросить.
Source = Tuple[str, Callable[[], Rows]]

BACKEND_MINIMAX = "minimax"
BACKEND_DEEPSEEK = "deepseek"
BACKEND_DDGS = "ddgs"
BACKEND_WEATHER = "open-meteo"
BACKEND_NEWS = "rss"
BACKEND_RATES = "rates"
#: Где погода, если места не назвали: переменная окружения и обычный ответ.
HOME_ENV, HOME = "HOME_PLACE", "Москва"
#: Новостей — не меньше: из трёх подряд идущих главное может и выпасть.
NEWS_MIN = 6
#: Причины отказа — не ответил никто, искать нечего (поле ``reason``: по нему диалог выбирает фразу).
SEARCH_UNAVAILABLE, EMPTY_QUERY = "search_unavailable", "empty_query"
MINIMAX_SEARCH_URL = "https://api.minimax.io/v1/coding_plan/search"
MINIMAX_KEY_ENV = "MINIMAX_API_KEY"
DEEPSEEK_SEARCH_URL = "https://api.deepseek.com/v1/tools/search"
DEEPSEEK_KEY_ENV = "DEEPSEEK_API_KEY"
#: API: запрос 1–128 символов.
DEEPSEEK_QUERY_MAX = 128
#: Вместе — внутри срока класса ``query`` (15 с, ``rob_box_dialog.knowledge.ACTION_CLASSES``) с запасом в секунду.
#: MiniMax с колонки 28.12.2026: девять запросов, от 1,1 до 3,4 с.
MINIMAX_TIMEOUT_S = 5.0
DEEPSEEK_TIMEOUT_S = 4.0
DDGS_TIMEOUT_S = 5
#: Погода ждёт дважды: место и прогноз.
LIVE_TIMEOUT_S = 6.0
#: Прогноз, лента и курс за десять минут не меняются; источник молчит — годится ответ не старше трёх часов. На колонке
#: 27.12.2026 прогноз приходил то за полсекунды, то за девять. Место на карте не переезжает — его помним всегда.
KEEP_S, STALE_S, KEPT_MAX = 600.0, 3 * 3600.0, 32
#: Прогноз дома спрашиваем сами вдвое чаще, чем он стареет: один провал сети вопросу не виден.
HOME_EVERY_S = KEEP_S / 2
MAX_RESULTS = 10
SNIPPET_CHARS = 280
#: ``summary`` DeepSeek написан для модели и длиннее сниппета DuckDuckGo; обрезка — потолок на токены.
SUMMARY_CHARS = 500
#: Честная причина по коду HTTP у DeepSeek и по ``base_resp.status_code`` у MiniMax (остальные — просто код).
_DEEPSEEK_WHY = {401: "ключ отвергнут", 402: "на балансе пусто", 429: "лимит запросов"}
_MINIMAX_WHY = {1004: "ключ отвергнут", 1008: "на балансе пусто", 1002: "лимит запросов", 2056: "лимит подписки",
                2062: "лимит запросов"}


@dataclass(frozen=True)
class SearchAnswer:
    """Итог поиска: ``data`` — строки и кто их дал, ``note`` — что модели знать, когда строк нет."""

    success: bool
    data: Dict[str, Any]
    note: str = ""
    error: Optional[str] = None


class _Silent(Exception):
    """Источник не ответил, и причина уже названа словами — это не «ничего не найдено»."""


@lru_cache(maxsize=1)
def _certificates() -> Optional[ssl.SSLContext]:
    """Корневые сертификаты — из ``certifi``, если он стоит: у Питона на колонке системных нет."""
    try:
        import certifi
    except ImportError:
        return None
    return ssl.create_default_context(cafile=certifi.where())


def urllib_transport(
    method: str, url: str, headers: Mapping[str, str], body: Optional[bytes], timeout: float,
) -> Tuple[int, bytes]:
    """Боевой HTTP. Ошибка сервера — его код и тело, сеть подвела — ``OSError``."""
    request = urllib.request.Request(url, data=body, method=method, headers=dict(headers))
    try:
        with urllib.request.urlopen(request, timeout=timeout, context=_certificates()) as reply:  # noqa: S310
            return reply.status, reply.read()
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read()


class WebSearch:
    """Кого спросить, решает код: погоду, курсы и новости — у того, кто за них отвечает, остальное — у поисковиков."""

    def __init__(
        self, log: Any, *, transport: Transport = urllib_transport, environ: Optional[Mapping[str, str]] = None,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._log = log  # ``info``, ``warning`` и ``error``: логгер узла ROS, ``logging`` или лог колонки
        self._transport = transport
        self._environ = os.environ if environ is None else environ
        self._clock = clock
        self._kept: Dict[str, Tuple[float, bytes]] = {}  # адрес → когда и что ответил

    def find(self, query: str, max_results: int = 5) -> SearchAnswer:
        """Свежие строки по запросу. Источник промолчал — следующий; промолчали все — отказ, а не «0 результатов»."""
        query = (query or "").strip()
        if not query:
            return SearchAnswer(False, {"status": "rejected", "reason": EMPTY_QUERY},
                                "Пустой поисковый запрос — уточни, что искать.", EMPTY_QUERY)
        silent: List[Tuple[str, str]] = []
        for backend, ask in self._sources(query, max(1, min(int(max_results or 5), MAX_RESULTS))):
            try:
                rows = ask()
            except Exception as exc:  # noqa: BLE001 — сеть, лимит, чужой ответ: источник промолчал
                why = str(exc) if isinstance(exc, _Silent) else f"{type(exc).__name__}: {str(exc)[:200]}"
                silent.append((backend, why))
                self._log.warning(f"[search_web] query={query[:60]!r} backend={backend} не дал ответа: {why}")
                continue
            return self._found(query, backend, rows, [name for name, _ in silent])
        return self._unavailable(query, silent)

    def keep_home_forecast(self, pause: Callable[[float], Any] = time.sleep) -> None:
        """Прогноз дома — всегда под рукой. Для потока-демона того, кто держит поиск: сама не кончается.

        Сеть площадки приступами отвечает по 4–7 с (rob_box_project#7011), и «какая погода» ждала её в момент вопроса:
        27.12.2026 — тринадцать секунд и отказ. Спрашиваем заранее — вопрос берёт готовое, приступ ему не виден.
        """
        while True:
            try:
                weather.rows("", lambda url: self._get_json(url, HOME_EVERY_S), self._home())
            except Exception as exc:  # noqa: BLE001 — источник молчит, и прежнего нет: спросим через срок
                self._log.warning(f"[search_web] прогноз дома не пришёл: {type(exc).__name__}: {str(exc)[:200]}")
            pause(HOME_EVERY_S)

    def _home(self) -> str:
        return str(self._environ.get(HOME_ENV) or HOME)

    def _sources(self, query: str, count: int) -> List[Source]:
        """Кого спросить, по порядку. О погоде, курсах и новостях — одного: старое из поиска хуже отказа."""
        now = datetime.now(timezone.utc)
        if weather.asked(query) is not None:
            return [(BACKEND_WEATHER, lambda: weather.rows(query, self._get_json, self._home()))]
        money = rates.asked(query, now.year)
        if money:
            return [(BACKEND_RATES, lambda: rates.rows(money, self._get))]
        feed = news.asked(query)
        if feed is not None:
            return [(BACKEND_NEWS, lambda: news.rows(feed, self._get, now, max(count, NEWS_MIN)))]
        return [
            (BACKEND_MINIMAX, lambda: self._minimax(query, count)),
            (BACKEND_DEEPSEEK, lambda: self._deepseek(query, count)),
            (BACKEND_DDGS, lambda: self._ddgs(query, count)),
        ]

    def _found(self, query: str, backend: str, rows: Rows, silent: List[str]) -> SearchAnswer:
        """Источник ответил. Пусто (так отвечают DeepSeek, словарь мест и лента) — «ничего по этой строке»."""
        self._log.info(f"[search_web] query={query[:60]!r} → {len(rows)} results backend={backend}")
        data = {"query": query, "results": rows, "backend": backend}
        if rows:
            return SearchAnswer(True, data)
        # 07.10: пустая выдача по одной строке («"танец маленьких утят" ноты RTTTL OR melody») стала у робота «в сети
        # нет». Код называет, что именно искали.
        return SearchAnswer(True, {**data, "tried": [*silent, backend]}, (
            f"Поиск ({backend}) по строке {query!r} вернул 0 результатов — это про эту строку, а не про то, что такого "
            "нет в сети. Попробуй переформулировать или уточнить."
        ))

    def _unavailable(self, query: str, silent: List[Tuple[str, str]]) -> SearchAnswer:
        """Не ответил никто: отказ с причиной, а не «0 результатов» (ADR-0148, #4026)."""
        error = f"{SEARCH_UNAVAILABLE}: " + "; ".join(f"{backend}: {why}" for backend, why in silent)
        self._log.error(f"[search_web] query={query[:60]!r} {error}")
        return SearchAnswer(
            False,
            {"status": "rejected", "reason": SEARCH_UNAVAILABLE, "query": query, "results": [],
             "tried": [backend for backend, _ in silent]},
            "Поиск в интернете не дал надёжного ответа: источники недоступны или промолчали, подтвердить, что ничего "
            "нет, не удалось — это сбой, а не «ничего не найдено».",
            error,
        )

    # ── Источники ────────────────────────────────────────────────────────

    def _get(self, url: str, keep_s: float = KEEP_S) -> bytes:
        """Ответ по адресу: недавний — из памяти, источник молчит — и не самый свежий."""
        at, kept = self._kept.get(url, (float("-inf"), b""))
        age = self._clock() - at
        if age < keep_s or kept and url.startswith(weather.PLACES_URL):
            return kept
        try:
            status, raw = self._transport("GET", url, {"User-Agent": "rob-box"}, None, LIVE_TIMEOUT_S)
            if status != 200:
                raise _Silent(f"HTTP {status}")
        except Exception as exc:  # noqa: BLE001 — что бы ни подвело, прежний ответ ещё годен
            if age >= STALE_S:
                raise
            self._log.warning(f"[search_web] {url[:60]} молчит ({exc}) — ответ {age / 60:.0f} мин назад")
            return kept
        self._kept.pop(url, None)
        self._kept[url] = (self._clock(), raw)
        for old in list(self._kept)[:-KEPT_MAX]:
            self._kept.pop(old, None)  # прогноз дома спрашивает другой поток
        return raw

    def _get_json(self, url: str, keep_s: float = KEEP_S) -> Mapping[str, Any]:
        return json.loads(self._get(url, keep_s))

    def _ddgs(self, query: str, count: int) -> Rows:
        """DuckDuckGo. Ошибка библиотеки, «No results found» и пустая выдача — одно: блок источника от промаха не
        отличить, вердикта нет."""
        engine = _ddgs_class()
        if engine is None:
            raise _Silent("пакет ddgs не установлен")
        with engine(timeout=DDGS_TIMEOUT_S) as ddgs:
            found = list(ddgs.text(query, max_results=count, region="wt-wt", backend="duckduckgo"))
        rows = _rows((r.get("title"), r.get("body"), r.get("href"), None) for r in found)
        if not rows:
            raise _Silent("выдача пуста — от блока источника не отличить, вердикта нет")
        return rows

    def _minimax(self, query: str, count: int) -> Rows:
        """Поиск из подписки MiniMax. Сколько строк отдать, она не спрашивает: отдаёт до десятка."""
        told = self._ask(MINIMAX_SEARCH_URL, MINIMAX_KEY_ENV, {"q": query}, MINIMAX_TIMEOUT_S, {})
        base = told.get("base_resp")
        status = base.get("status_code") if isinstance(base, dict) else None
        if status:
            raise _Silent(_why(status, _MINIMAX_WHY))
        rows = _rows((r.get("title"), r.get("snippet"), r.get("link"), r.get("date")) for r in _pages(told, "organic"))
        if not rows:
            raise _Silent("выдача пуста — спрашиваем следующего")
        return rows[:count]

    def _deepseek(self, query: str, count: int) -> Rows:
        told = self._ask(DEEPSEEK_SEARCH_URL, DEEPSEEK_KEY_ENV, {"query": query[:DEEPSEEK_QUERY_MAX], "count": count},
                         DEEPSEEK_TIMEOUT_S, _DEEPSEEK_WHY)
        return _rows(((r.get("title"), r.get("summary") or r.get("snippet"), r.get("url"), r.get("date"))
                      for r in _pages(told, "results")), SUMMARY_CHARS)

    def _ask(self, url: str, key_env: str, wish: Mapping[str, Any], timeout: float, whys: Mapping[int, str]) -> dict:
        """Спросить источник с ключом. Нет ключа, отказ или не JSON — источник не ответил."""
        key = str(self._environ.get(key_env) or "").strip()
        if not key:
            raise _Silent(f"нет ключа {key_env} — ступень пропущена")
        headers = {"Authorization": f"Bearer {key}", "Content-Type": "application/json"}
        body = json.dumps(wish, ensure_ascii=False).encode("utf-8")
        status, raw = self._transport("POST", url, headers, body, timeout)
        if status != 200:
            raise _Silent("HTTP " + _why(status, whys))
        try:
            told = json.loads(raw)
        except ValueError as exc:
            raise _Silent(f"ответ не разобрать: {type(exc).__name__}") from exc
        if not isinstance(told, dict):
            raise _Silent("ответ не разобрать: не объект")
        return told


def _ddgs_class() -> Optional[type]:
    """Класс DDGS или ``None``, если пакета нет. Импорт — при каждом поиске, а не при загрузке модуля: на старте узла он
    иногда не проходил, и поиск молчал до перезапуска (#1101)."""
    for package in ("ddgs", "duckduckgo_search"):
        try:
            return __import__(package, fromlist=["DDGS"]).DDGS
        except ImportError:
            continue
    return None


def _rows(found: Any, limit: int = SNIPPET_CHARS) -> Rows:
    """Строки выдачи для модели: ``{title, body, url[, date]}``; без текста строки нет."""
    rows = []
    for title, text, url, date in found:
        body = str(text or "").strip()
        if not body:
            continue
        if len(body) > limit:
            body = body[:limit].rstrip() + "..."
        row = {"title": str(title or "").strip(), "body": body, "url": str(url or "").strip()}
        rows.append({**row, "date": str(date)} if date else row)
    return rows


def _why(status: int, whys: Mapping[int, str]) -> str:
    return f"{status} ({whys[status]})" if status in whys else str(status)


def _pages(told: Mapping[str, Any], field: str) -> List[Mapping[str, Any]]:
    """Страницы из ответа; без ``field[]`` — источник не ответил."""
    pages = told.get(field)
    if not isinstance(pages, list):
        raise _Silent(f"в ответе нет {field}[]")
    return [page for page in pages if isinstance(page, dict)]
