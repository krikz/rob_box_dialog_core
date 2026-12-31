"""DeepSeek молчит — ход не ждёт: сторож молчания, как у MiniMax (#2718, #2939), и для DeepSeek (0.7.369).

Робот 28.12.2026 16:25Z: DeepSeek — основной мозг с утра этого дня, один его вызов на «когда увидишь …, передай …» шёл
42 с (в журнале два скрытых «Retrying request» OpenAI SDK), человек всё это время ждал молча; MiniMax в цепочке не
позвали. У MiniMax сторож был: нет ответа за 10 с — следующий провайдер, повторы SDK выключены. Здесь — тот же
сторож у обёртки DeepSeek, а таблица провайдеров включает его агентским цепочкам. Сеть не трогаем: клиент SDK поддельный.
"""

from __future__ import annotations

import asyncio
import time
from typing import Any, AsyncIterator

import httpx
import pytest
from rob_box_llm.chat_api import APITimeoutError

from rob_box_harness.health import HealthAwareFallbackLLM, HealthCache
from rob_box_harness.providers.catalog import build_provider
from rob_box_harness.providers.deepseek import HarnessDeepSeekProvider
from rob_box_harness.providers.first_chunk import FIRST_CHUNK_TIMEOUT_S, FirstChunkTimeoutError, ask_again
from rob_box_harness.providers.minimax import DEFAULT_FIRST_CHUNK_TIMEOUT_S
from rob_box_harness.providers.minimax import FirstChunkTimeoutError as MiniMaxFirstChunkTimeoutError
from rob_box_harness.providers.reasoning import REASONING_COMPLETE_TIMEOUT_S, TURN_REASONING
from rob_box_harness.providers.retry import RetryPolicy
from rob_box_llm.errors import TimeoutError as LLMTimeoutError
from rob_box_llm.provider import LLMMessage, LLMResponse

#: Сторож в тестах — доли секунды; «висит» — дольше любого теста.
GUARD_S = 0.2
HANG_S = 30.0


class _Message:
    def __init__(self, content: str = "") -> None:
        self.content = content
        self.tool_calls = None


class _Choice:
    def __init__(self, message: Any = None, delta: Any = None, finish_reason: str | None = None) -> None:
        self.message = message
        self.delta = delta
        self.finish_reason = finish_reason


class _Usage:
    prompt_tokens = 1
    completion_tokens = 1
    total_tokens = 2


class _Response:
    def __init__(self, choices: list[_Choice], usage: Any = None) -> None:
        self.choices = choices
        self.usage = usage


def _answer(content: str) -> _Response:
    return _Response([_Choice(message=_Message(content), finish_reason="stop")], usage=_Usage())


class _Completions:
    """``chat.completions`` поддельного SDK: ответы по очереди; ответ — значение, исключение или «висеть»."""

    def __init__(self, *replies: Any) -> None:
        self.replies = list(replies)
        self.calls = 0

    async def create(self, **kwargs: Any) -> Any:
        self.calls += 1
        reply = self.replies.pop(0) if self.replies else "hang"
        if reply == "hang":
            await asyncio.sleep(HANG_S)
        if isinstance(reply, BaseException):
            raise reply
        if kwargs.get("stream"):
            return self._chunks(reply)
        return _answer(reply)

    async def _chunks(self, content: str) -> AsyncIterator[_Response]:
        yield _Response([_Choice(delta=_Message(content), finish_reason="stop")])


class _Client:
    def __init__(self, *replies: Any) -> None:
        self.chat = type("Chat", (), {})()
        self.chat.completions = _Completions(*replies)

    async def close(self) -> None:
        return None


def _deepseek(*replies: Any, guard: float | None = GUARD_S, attempts: int = 3) -> tuple[HarnessDeepSeekProvider, _Client]:
    client = _Client(*replies)
    provider = HarnessDeepSeekProvider(
        api_key="sk-test", client=client, first_chunk_timeout_s=guard,
        retry=RetryPolicy(max_attempts=attempts, backoff_base=0.0, backoff_jitter=0.0),
    )
    return provider, client


def _said(text: str = "робот, когда увидишь Лотмана, передай привет") -> list[LLMMessage]:
    return [LLMMessage(role="user", content=text)]


def _timed(coroutine: Any) -> tuple[Any, float]:
    started = time.monotonic()
    try:
        return asyncio.run(coroutine), time.monotonic() - started
    except BaseException as exc:  # noqa: BLE001 - тест смотрит и на исключение, и на время
        return exc, time.monotonic() - started


def test_the_guard_is_the_one_minimax_has():
    assert FIRST_CHUNK_TIMEOUT_S == DEFAULT_FIRST_CHUNK_TIMEOUT_S == 10.0
    assert MiniMaxFirstChunkTimeoutError is FirstChunkTimeoutError, "прежний импорт из minimax — тот же класс"
    assert issubclass(FirstChunkTimeoutError, LLMTimeoutError), "health-цепочка считает его временным отказом"


def test_silent_deepseek_gives_up_at_the_guard_and_is_not_retried():
    provider, client = _deepseek("hang", "поздний ответ")
    error, took = _timed(provider.complete(_said()))
    assert isinstance(error, FirstChunkTimeoutError) and error.provider == "deepseek"
    assert took < GUARD_S + 1.0, f"ждали {took:.1f} с при стороже {GUARD_S} с"
    assert client.chat.completions.calls == 1, "молчащего не повторяем: ход уходит к следующему провайдеру"


def test_an_answer_in_time_is_untouched():
    provider, client = _deepseek("Привет!")
    response, _took = _timed(provider.complete(_said()))
    assert isinstance(response, LLMResponse) and response.content == "Привет!"
    assert client.chat.completions.calls == 1


def test_a_long_answer_is_not_cut():
    """31.12.2026: сторож ждал весь ответ, а сказка на 766 токенов идёт 8,9 с из его десяти. Теперь он ждёт слова."""
    provider, client = _deepseek()

    async def tale(**_kwargs: Any) -> AsyncIterator[_Response]:
        async def pieces() -> AsyncIterator[_Response]:
            for word in ("Жили", "-были", " дед", " да", " баба."):
                await asyncio.sleep(GUARD_S / 2)
                yield _Response([_Choice(delta=_Message(word))])
            yield _Response([_Choice(delta=_Message(), finish_reason="stop")])
        return pieces()

    client.chat.completions.create = tale
    response, took = _timed(provider.complete(_said()))
    assert isinstance(response, LLMResponse) and response.content == "Жили-были дед да баба."
    assert took > 2 * GUARD_S


def test_the_silent_one_is_asked_once_more():
    """Робот 29.12.2026 трижды за вечер ждал молчащего все десять секунд. Второй такой же вопрос отвечает раньше."""
    client = _Client("hang", "Здесь!")
    provider = HarnessDeepSeekProvider(api_key="sk-test", client=client, first_chunk_timeout_s=lambda: 5.0,
                                       ask_again=lambda: asyncio.sleep(GUARD_S))
    response, took = _timed(provider.complete(_said()))
    assert isinstance(response, LLMResponse) and response.content == "Здесь!"
    assert client.chat.completions.calls == 2 and took < 2.0


def test_a_reasoning_turn_is_not_asked_twice():
    """Думать дважды - вдвое дороже, а молчать, пока думает, модель вправе."""
    client = _Client("hang")
    provider = HarnessDeepSeekProvider(api_key="sk-test", client=client, first_chunk_timeout_s=GUARD_S,
                                       ask_again=lambda: asyncio.sleep(0))

    async def turn() -> Any:
        token = TURN_REASONING.set(True)
        try:
            return await asyncio.wait_for(provider.complete(_said()), 3 * GUARD_S)
        finally:
            TURN_REASONING.reset(token)

    error, _took = _timed(turn())
    assert isinstance(error, asyncio.TimeoutError) and client.chat.completions.calls == 1


def test_a_transient_failure_is_still_retried_visibly():
    """Обрыв соединения — прежний свой повтор (его видно в журнале); повторов SDK у агентских цепочек нет."""
    dropped = APITimeoutError(request=httpx.Request("POST", "https://api.deepseek.com/chat/completions"))
    provider, client = _deepseek(dropped, "Со второго раза.")
    response, _took = _timed(provider.complete(_said()))
    assert isinstance(response, LLMResponse) and response.content == "Со второго раза."
    assert client.chat.completions.calls == 2


def test_without_the_guard_it_waits_as_before():
    """``first_chunk_timeout_s=None`` (прямые сборки, тесты) — поведение до 0.7.369: сторожа нет."""
    provider, _client = _deepseek("Ответ.", guard=None)
    assert provider._first_chunk_timeout_s is None and provider._complete_deadline_s(tuple(_said())) is None


def test_a_reasoning_turn_waits_as_long_as_at_minimax():
    provider, _client = _deepseek(guard=10.0)
    token = TURN_REASONING.set(True)
    try:
        assert provider._complete_deadline_s(tuple(_said())) == max(10.0, REASONING_COMPLETE_TIMEOUT_S)
    finally:
        TURN_REASONING.reset(token)
    assert provider._complete_deadline_s(tuple(_said())) == 10.0


def test_a_silent_stream_gives_up_at_the_guard_too():
    provider, client = _deepseek("hang", "поздно")

    async def first_chunk() -> Any:
        async for chunk in provider.stream(_said()):
            return chunk
        return None

    error, took = _timed(first_chunk())
    assert isinstance(error, FirstChunkTimeoutError)
    assert took < GUARD_S + 1.0 and client.chat.completions.calls == 1


def test_the_turn_gets_its_answer_from_minimax_while_deepseek_is_silent():
    """Как в цепочке робота ``deepseek,minimax``: DeepSeek молчит — в этом же ходе отвечает MiniMax."""
    silent, _client = _deepseek("hang")

    class _MiniMax:
        name = "minimax"
        calls = 0

        async def complete(self, messages: Any, *, tools: Any = (), settings: Any = None) -> LLMResponse:
            _MiniMax.calls += 1
            return LLMResponse(content="Хорошо, передам.", finish_reason="stop")

    chain = HealthAwareFallbackLLM([silent, _MiniMax()], cache=HealthCache())
    response, took = _timed(chain.complete(_said()))
    assert isinstance(response, LLMResponse) and response.content == "Хорошо, передам."
    assert chain.answered_by == "minimax" and _MiniMax.calls == 1
    assert took < GUARD_S + 1.5, f"ход ждал {took:.1f} с"


def test_the_robot_chain_builds_deepseek_with_the_guard_and_no_sdk_retries(monkeypatch: pytest.MonkeyPatch):
    for key in ("DEEPSEEK_API_KEY", "MINIMAX_API_KEY"):
        monkeypatch.setenv(key, "sk-test")
    provider = build_provider("deepseek")
    assert isinstance(provider, HarnessDeepSeekProvider)
    assert provider._first_chunk_timeout_s == FIRST_CHUNK_TIMEOUT_S
    assert provider._inner._client.max_retries == 0, "скрытые повторы SDK: 28.12 два «Retrying request» за 42 с"
    assert provider._ask_again is ask_again and build_provider("minimax")._ask_again is ask_again
