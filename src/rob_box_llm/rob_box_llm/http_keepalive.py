"""Сколько HTTP-клиенты провайдеров держат простаивающее соединение (rob_box_project#6719).

httpx по умолчанию закрывает соединение через 5 с простоя (``keepalive_expiry``). Между репликами робота обычно
дольше 5 с, и почти каждая озвучка и каждый ход модели заново делали TCP+TLS: в норме 0,1–0,4 с, а когда путь к
иностранным хостам тормозит — 7–15 с
(проба 21.12.2026 с ПК владельца: новое соединение к ``api.deepseek.com`` 6,6–10,8 с, к ``api.minimax.io``
10,7–14,6 с; переиспользованное после 130 с простоя — 0,3 с). Серверы DeepSeek и MiniMax простаивающее соединение
не закрывают раньше 130 с; держим 100 с — с запасом ниже. Закроет сервер раньше — httpcore откроет новое, как прежде.
"""

from __future__ import annotations

import httpx

#: Сколько секунд клиент держит простаивающее соединение к провайдеру.
DEFAULT_KEEPALIVE_EXPIRY_S: float = 100.0


def lasting_client() -> httpx.AsyncClient:
    """HTTP-клиент модели: соединение живёт между репликами, одновременных запросов — сколько угодно."""
    return httpx.AsyncClient(follow_redirects=True, limits=httpx.Limits(
        max_connections=1000, max_keepalive_connections=100, keepalive_expiry=DEFAULT_KEEPALIVE_EXPIRY_S))
