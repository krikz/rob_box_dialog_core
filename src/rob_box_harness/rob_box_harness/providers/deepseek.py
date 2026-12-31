"""``DeepSeekProvider`` — the harness-side DeepSeek LLM-provider.

This module is the **integration layer** between the
:class:`rob_box_harness.config.HarnessConfig` schema and the
production-grade :class:`rob_box_llm.providers.deepseek.DeepSeekProvider`
that already implements the full :class:`rob_box_llm.LLMProvider`
contract.

The class provided here adds three harness-side affordances on top of
the upstream provider, mirroring :class:`HarnessMiniMaxProvider`:

1. **Authentication via env only** — the API key is read from
   ``DEEPSEEK_API_KEY`` (or supplied explicitly via ``api_key=``). The
   harness refuses to silently fall back to a YAML-embedded literal,
   per ADR-0001 §2.5.2 ("Every secret enters through env, never
   inline").
2. **A convenience ``chat(messages, **kwargs)`` method** — wraps
   :meth:`LLMProvider.complete` so callers can pass ``temperature=``,
   ``max_tokens=`` etc. positionally / by keyword without first
   building an :class:`LLMSettings` object. The full ``complete`` /
   ``stream`` API is still available for callers that need it.
3. **Optional retry with exponential backoff** — when the upstream
   provider raises :class:`RateLimitError` or :class:`TimeoutError`
   (transient only), the call is retried with
   ``delay = base * (2 ** attempt) + jitter``. :class:`AuthError`,
   :class:`ContentFilterError` and :class:`CapabilityUnavailableError`
   bypass the retry — they are programming errors, not transient
   failures.

The class is async-end-to-end (``asyncio``) and exposes the canonical
``name = "deepseek"`` so the harness registry's fallback chain
(``[deepseek, minimax, mimo]``) can pick it by name.
"""

from __future__ import annotations

import asyncio
import logging
import os
from typing import Any, AsyncIterator, Awaitable, Callable, Iterable, Mapping

from rob_box_llm.chat_api import ChatClient

from rob_box_harness.errors import ConfigError
# Сторож молчания — тот же, что у MiniMax (#2718, #2939; DeepSeek с 0.7.369).
from rob_box_harness.providers.first_chunk import FirstChunkTimeoutError, Seconds, await_with_deadline, seconds
from rob_box_harness.providers.reasoning import REASONING_COMPLETE_TIMEOUT_S, is_reasoning_call
# Ретрай-политика — одна на харнес (providers/retry.py). Раньше здесь
# лежала своя копия класса, дословно совпадавшая с копией в minimax.py,
# но БУДУЧИ другим объектом (карточка W6-1). Имя оставлено в модуле:
# по нему ходят providers/__init__.py, providers/mimo.py и тесты.
from rob_box_harness.providers.retry import RetryPolicy
from rob_box_llm.errors import (
    AuthError,
    CapabilityUnavailableError,
    ContentFilterError,
    ProviderError,
    RateLimitError,
    SilentProviderError,
    TimeoutError,
)
from rob_box_llm.providers.deepseek import HOME, NO_THINKING_BODY
from rob_box_llm.providers.deepseek import DeepSeekProvider as _UpstreamDeepSeekProvider
from rob_box_llm.provider import (
    LLMChunk,
    LLMMessage,
    LLMProvider,
    LLMResponse,
    LLMSettings,
    ProviderCapabilities,
)

DEFAULT_BASE_URL: str = _UpstreamDeepSeekProvider.DEFAULT_BASE_URL
DEFAULT_MODEL: str = _UpstreamDeepSeekProvider.DEFAULT_MODEL

__all__ = [
    "DeepSeekProvider",
    "HarnessDeepSeekProvider",
    "build_deepseek_provider",
    "RetryPolicy",
    "DEEPSEEK_API_KEY_ENV",
    # Re-exports
    "DEFAULT_BASE_URL",
    "DEFAULT_MODEL",
    "HOME",
    "NO_THINKING_BODY",
]

_log = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Module-level constants
# ---------------------------------------------------------------------------

#: Canonical env var that holds the DeepSeek API key. ADR-0001 §2.5.2
#: mandates that every secret enters the system through the OS env,
#: never as a YAML literal. ``build_deepseek_provider`` reads this var
#: when no explicit ``api_key=`` is supplied. Через MiniMax (``DEEPSEEK_VIA=minimax``) ключ - его.
DEEPSEEK_API_KEY_ENV: str = HOME.key_env


async def _aclose_quietly(stream: Any) -> None:
    """Закрыть внутренний стрим, не маскируя настоящую ошибку (как у MiniMax, #1280/#2939)."""
    aclose = getattr(stream, "aclose", None)
    if aclose is None:
        return
    try:
        await aclose()
    except Exception:  # noqa: BLE001 — best-effort cleanup
        pass


# ---------------------------------------------------------------------------
# Harness-side DeepSeekProvider
# ---------------------------------------------------------------------------


class HarnessDeepSeekProvider(LLMProvider):  # type: ignore[misc]
    """Harness-friendly wrapper around :class:`DeepSeekProvider`.

    The class is itself an :class:`LLMProvider` — it ``IS-A`` the
    contract — so it can be passed directly to ``harness.llm`` like
    any other provider. The harness gains:

    * automatic env-based auth (``DEEPSEEK_API_KEY``),
    * a friendly ``chat(messages, **kwargs)`` shortcut,
    * exponential-backoff retries on transient errors,
    * idempotent ``aclose()``.

    Parameters
    ----------
    api_key:
        The DeepSeek API key. If ``None``, the provider reads
        ``DEEPSEEK_API_KEY`` from ``os.environ``. The key is never
        logged.
    model:
        Default model name: ``rob_box_llm.DeepSeekProvider.DEFAULT_MODEL`` (``deepseek-flash``, текущая Flash DeepSeek).
    base_url:
        Endpoint URL. Defaults to ``https://api.deepseek.com``.
    timeout:
        Per-request timeout in seconds. Forwarded to the HTTP client.
    retry:
        :class:`RetryPolicy` for transient failures. Pass
        ``RetryPolicy(max_attempts=1)`` to disable retries.
    client:
        Optional pre-built ``ChatClient`` client. Useful for tests
        that need to inject a mock transport.
    first_chunk_timeout_s:
        Сторож молчания (#2718): ни слова дольше этого — :class:`FirstChunkTimeoutError` без своих повторов, и
        health-цепочка зовёт следующий провайдер. С ним ``complete()`` читает ответ по мере поступления (0.7.389,
        ``rob_box_llm.pieces``): длинный не обрывается. Ход с рассуждением ждёт слова не меньше
        ``REASONING_COMPLETE_TIMEOUT_S``. Можно функцией — у кого срок бывает разным. ``None`` — не сторожит (по
        умолчанию; агентские цепочки включают его в ``catalog.build_provider``). Робот 28.12.2026: без сторожа один
        вызов DeepSeek шёл 42 с, человек ждал молча.
    ask_again:
        Возвращается, когда молчащего пора спросить ещё раз: ответит тот запрос, что заговорит раньше. Только вместе со
        сторожем и не в ходе с рассуждением. ``None`` — не переспрашивать.
    sdk_max_retries:
        Скрытые повторы ``ChatClient``: ``None`` — по умолчанию SDK (два), агентские цепочки передают 0 — повторы
        только свои, видимые в журнале (#2939).
    """

    name = "deepseek"

    def __init__(
        self,
        *,
        api_key: str | None = None,
        model: str = DEFAULT_MODEL,
        base_url: str = DEFAULT_BASE_URL,
        timeout: float = 30.0,
        retry: RetryPolicy | None = None,
        client: ChatClient | None = None,
        first_chunk_timeout_s: Seconds | None = None,
        ask_again: Callable[[], Awaitable[Any]] | None = None,
        sdk_max_retries: int | None = None,
    ) -> None:
        resolved_key = api_key or os.environ.get(DEEPSEEK_API_KEY_ENV)
        if not resolved_key:
            raise ConfigError(
                f"deepseek: missing API key; set the {DEEPSEEK_API_KEY_ENV} "
                "env var or pass api_key= explicitly",
                section="llm.api_key",
            )

        self._inner: _UpstreamDeepSeekProvider = _UpstreamDeepSeekProvider(
            base_url=base_url,
            api_key=resolved_key,
            model=model,
            timeout=timeout,
            client=client,
            max_retries=sdk_max_retries,
        )
        self._retry: RetryPolicy = retry or RetryPolicy()
        self._first_chunk_timeout_s: Seconds | None = first_chunk_timeout_s
        self._ask_again = ask_again
        self._closed: bool = False

    # ---- capability introspection ----------------------------------------

    @property
    def capabilities(self) -> ProviderCapabilities:
        """Forward to the upstream provider."""
        return self._inner.capabilities

    def capabilities_for(self, model: str | None) -> ProviderCapabilities:
        """Capabilities narrowed to a specific model name."""
        return self._inner.capabilities_for(model)

    # ---- LLMProvider contract -------------------------------------------

    async def complete(
        self,
        messages: Iterable[LLMMessage],
        *,
        tools: Iterable[Mapping[str, Any]] = (),
        settings: LLMSettings | None = None,
    ) -> LLMResponse:
        """Whole answer with retries; молчит дольше сторожа — :class:`FirstChunkTimeoutError`."""
        messages = tuple(messages)
        return await self._call_with_retry(
            self._inner.complete, messages, tools=tools, settings=settings,
            deadline_s=self._complete_deadline_s(messages),
            again=None if is_reasoning_call(messages) else self._ask_again,
        )

    def _complete_deadline_s(self, messages: tuple[LLMMessage, ...]) -> float | None:
        """Сколько ``complete()`` терпит молчание; ход с рассуждением — не меньше ``REASONING_COMPLETE_TIMEOUT_S`` (как
        у MiniMax)."""
        base = seconds(self._first_chunk_timeout_s)
        if base is None or not is_reasoning_call(messages):
            return base
        return max(base, REASONING_COMPLETE_TIMEOUT_S)

    async def _within(self, awaitable: Any, deadline_s: float | None, *, op: str) -> Any:
        """Дождаться ответа не дольше ``deadline_s`` (``None`` — сколько угодно). Не дождались —
        :class:`FirstChunkTimeoutError`: провайдер молчит, ход идёт к следующему."""
        if deadline_s is None:
            return await awaitable
        try:
            return await await_with_deadline(awaitable, deadline_s)
        except asyncio.TimeoutError as exc:
            raise self._silent(op, deadline_s) from exc

    def _silent(self, op: str, deadline_s: float) -> FirstChunkTimeoutError:
        """Провайдер молчит — отметить в журнале."""
        _log.warning(
            "%s: %s: ни слова за %.1f с — считаем провайдера молчащим, дальше fallback-цепочка", self.name, op, deadline_s,
        )
        _log.info(
            f"[llm_fallback_metric] provider={self.name} reason=first_chunk_timeout op={op} "
            f"timeout_s={deadline_s:.0f} action=fallback"
        )
        return FirstChunkTimeoutError(f"{self.name}: {op} first-byte timeout after {deadline_s:.1f}s", provider=self.name)

    async def stream(
        self,
        messages: Iterable[LLMMessage],
        *,
        tools: Iterable[Mapping[str, Any]] = (),
        settings: LLMSettings | None = None,
    ) -> AsyncIterator[LLMChunk]:
        """Run a streaming completion with retry on the initial request."""
        attempts = 0
        last_exc: BaseException | None = None
        while attempts < self._retry.max_attempts:
            attempts += 1
            try:
                inner_stream = self._inner.stream(
                    messages, tools=tools, settings=settings
                )
                try:
                    first_chunk = await self._within(
                        inner_stream.__anext__(), seconds(self._first_chunk_timeout_s), op="stream.peek",
                    )
                except BaseException:
                    # До очереди дело не дошло: её finally стрим не закроет (#1280, #2939).
                    await _aclose_quietly(inner_stream)
                    raise
                queue: asyncio.Queue[LLMChunk | BaseException | None] = asyncio.Queue()
                queue.put_nowait(first_chunk)

                async def _replay() -> AsyncIterator[LLMChunk]:
                    while True:
                        item = await queue.get()
                        if item is None:
                            return
                        if isinstance(item, BaseException):
                            raise item
                        yield item

                async def _drain() -> None:
                    try:
                        async for chunk in inner_stream:
                            await queue.put(chunk)
                    except BaseException as exc:  # noqa: BLE001
                        await queue.put(exc)
                    finally:
                        await queue.put(None)

                drain_task = asyncio.create_task(_drain())
                try:
                    async for chunk in _replay():
                        yield chunk
                finally:
                    # 🔴 FIX (issue #1280): barge-in — consumer отменён
                    # (CancelledError) или генератор закрыт (aclose).
                    # Раньше drain_task только cancel()'ился без await:
                    # если он в этот момент был между чанками
                    # (await queue.put), CancelledError не доходил до
                    # inner_stream — HTTP-запрос к провайдеру жил до
                    # конца генерации (трата квоты на старую тему,
                    # «робот добивает старую тему после смены»).
                    # Теперь дожидаемся drain_task и принудительно
                    # закрываем inner_stream — соединение рвётся сразу.
                    if not drain_task.done():
                        drain_task.cancel()
                    try:
                        await drain_task
                    except BaseException:
                        pass
                    aclose = getattr(inner_stream, "aclose", None)
                    if aclose is not None:
                        try:
                            await aclose()
                        except Exception:
                            pass
                return
            except FirstChunkTimeoutError:
                raise  # молчащий провайдер за следующие секунды не оживёт — сразу в fallback (#2939)
            except (RateLimitError, TimeoutError) as exc:
                last_exc = exc
                if attempts >= self._retry.max_attempts:
                    raise
                await asyncio.sleep(self._retry.delay_for(attempts))
                continue
        # Defensive — loop should have returned or raised.
        if last_exc is not None:
            raise last_exc
        raise ProviderError("deepseek: stream() exited unexpectedly")

    # ---- convenience chat() shortcut ------------------------------------

    async def chat(
        self,
        messages: Iterable[LLMMessage],
        *,
        temperature: float | None = None,
        max_tokens: int | None = None,
        top_p: float | None = None,
        tools: Iterable[Mapping[str, Any]] = (),
    ) -> LLMResponse:
        """Single-turn chat shortcut.

        Builds an :class:`LLMSettings` from the kwargs and forwards to
        :meth:`complete`. Equivalent to the upstream convenience.
        """
        settings_kwargs: dict[str, Any] = {}
        if temperature is not None:
            settings_kwargs["temperature"] = temperature
        if max_tokens is not None:
            settings_kwargs["max_tokens"] = max_tokens
        if top_p is not None:
            settings_kwargs["top_p"] = top_p
        settings = LLMSettings(**settings_kwargs) if settings_kwargs else None
        return await self.complete(messages, tools=tools, settings=settings)

    # ---- internal helpers -----------------------------------------------

    async def _call_with_retry(
        self,
        method: Any,
        messages: Iterable[LLMMessage],
        *,
        tools: Iterable[Mapping[str, Any]],
        settings: LLMSettings | None,
        deadline_s: float | None = None,
        again: Callable[[], Awaitable[Any]] | None = None,
    ) -> LLMResponse:
        guard = {} if deadline_s is None else {"silence_s": deadline_s, "again": again}
        attempts = 0
        last_exc: BaseException | None = None
        while attempts < self._retry.max_attempts:
            attempts += 1
            try:
                return await method(messages, tools=tools, settings=settings, **guard)
            except SilentProviderError as exc:  # за следующие секунды не оживёт — сразу в fallback (#2939)
                raise self._silent("complete", deadline_s) from exc
            except (RateLimitError, TimeoutError) as exc:
                last_exc = exc
                if attempts >= self._retry.max_attempts:
                    raise
                await asyncio.sleep(self._retry.delay_for(attempts))
                continue
        if last_exc is not None:
            raise last_exc
        raise ProviderError("deepseek: retry loop exited unexpectedly")

    # ---- lifecycle ------------------------------------------------------

    async def aclose(self) -> None:
        """Close the underlying client. Idempotent."""
        if self._closed:
            return
        await self._inner.aclose()
        self._closed = True


# ---------------------------------------------------------------------------
# Factory and aliases
# ---------------------------------------------------------------------------


def build_deepseek_provider(
    *,
    api_key: str | None = None,
    model: str = DEFAULT_MODEL,
    base_url: str = DEFAULT_BASE_URL,
    timeout: float = 30.0,
    retry: RetryPolicy | None = None,
    client: ChatClient | None = None,
    first_chunk_timeout_s: Seconds | None = None,
    ask_again: Callable[[], Awaitable[Any]] | None = None,
    sdk_max_retries: int | None = None,
) -> HarnessDeepSeekProvider:
    """Build a :class:`HarnessDeepSeekProvider` from explicit kwargs.

    All kwargs are optional — ``api_key`` falls back to the
    ``DEEPSEEK_API_KEY`` env var, and the rest default to upstream
    constants.
    """
    return HarnessDeepSeekProvider(
        api_key=api_key,
        model=model,
        base_url=base_url,
        timeout=timeout,
        retry=retry,
        client=client,
        first_chunk_timeout_s=first_chunk_timeout_s,
        ask_again=ask_again,
        sdk_max_retries=sdk_max_retries,
    )


#: Backwards-compatible alias. Earlier code refers to ``DeepSeekProvider``
#: as the public harness-side class; the upstream is now imported as
#: ``_UpstreamDeepSeekProvider`` for clarity.
DeepSeekProvider = HarnessDeepSeekProvider