"""Обёртки провайдеров LLM: ключ из окружения, повтор при временном отказе, ``chat(messages, **kwargs)``.

Запросы по HTTP делают провайдеры пакета ``rob_box_llm``; здесь — то, что нужно хосту вокруг них
(:mod:`.deepseek`, :mod:`.minimax`), таблица провайдеров (:mod:`.catalog`) и общая политика повторов (:mod:`.retry`).
"""

from __future__ import annotations

from rob_box_harness.providers.deepseek import (
    DEEPSEEK_API_KEY_ENV,
    DEFAULT_BASE_URL as DEEPSEEK_DEFAULT_BASE_URL,
    DEFAULT_MODEL as DEEPSEEK_DEFAULT_MODEL,
    DeepSeekProvider,
    HarnessDeepSeekProvider,
    build_deepseek_provider,
)
# Одна ретрай-политика на весь харнес — и на LLM-, и на TTS-половину.
# Раньше её брали отсюда (копия deepseek), а tts/__init__ — из minimax:
# два разных класса под одним именем (карточка W6-1).
from rob_box_harness.providers.retry import RetryPolicy
from rob_box_harness.providers.catalog import (
    LLM_PROVIDER_REGISTRY,
    build_provider,
    known_provider_names,
    resolve_api_key,
)
from rob_box_harness.providers.minimax import (
    DEFAULT_BASE_URL,
    DEFAULT_MODEL,
    DEFAULT_THINKING_POLICY,
    MINIMAX_API_KEY_ENV,
    MINIMAX_MAX_IMAGE_BYTES,
    HarnessMiniMaxProvider,
    MiniMaxProvider,
    MiniMaxRedactedLogFilter,
    build_minimax_provider,
)

__all__ = [
    # Well-known provider table (shared with dialog_node)
    "LLM_PROVIDER_REGISTRY",
    "build_provider",
    "known_provider_names",
    "resolve_api_key",
    # MiniMax (harness-side)
    "MiniMaxProvider",
    "HarnessMiniMaxProvider",
    "build_minimax_provider",
    "RetryPolicy",
    "MINIMAX_API_KEY_ENV",
    "DEFAULT_BASE_URL",
    "DEFAULT_MODEL",
    "DEFAULT_THINKING_POLICY",
    "MINIMAX_MAX_IMAGE_BYTES",
    "MiniMaxRedactedLogFilter",
    # DeepSeek (harness-side)
    "DeepSeekProvider",
    "HarnessDeepSeekProvider",
    "build_deepseek_provider",
    "DEEPSEEK_API_KEY_ENV",
    "DEEPSEEK_DEFAULT_BASE_URL",
    "DEEPSEEK_DEFAULT_MODEL",
]
