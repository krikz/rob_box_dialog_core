"""Ожидание с дедлайном, которое не ждёт признания отмены (issue #2939).

``asyncio.wait_for`` по таймауту отменяет внутреннюю корутину и затем
ЖДЁТ, пока та отмену признает. Если отмена застряла в транспорте SDK
(ретрай внутри ``AsyncOpenAI``, httpx/anyio), ``wait_for`` висит вместе
с ней — дедлайн first-chunk-гуарда #2718 превращается в «сколько SDK
захочет». Живой ход #2939 так провисел 3 минуты вместо 10 секунд.

:func:`await_with_deadline` отменяет ожидание и сразу бросает
``asyncio.TimeoutError``; брошенная задача дотлевает в фоне, её
исключение поглощается колбэком (без «Task exception was never
retrieved» в логе).
"""

from __future__ import annotations

import asyncio
from typing import Any, Awaitable

from rob_box_llm.errors import TimeoutError as _ProviderTimeoutError

__all__ = ["FIRST_CHUNK_TIMEOUT_S", "FirstChunkTimeoutError", "await_with_deadline"]

#: Сколько агентская цепочка ждёт ответа провайдера, прежде чем счесть его молчащим и уйти в следующий (#2718): для
#: ``complete()`` это весь ответ, для стрима — первый чанк. Обоснование числа — у
#: ``rob_box_harness.providers.minimax.DEFAULT_FIRST_CHUNK_TIMEOUT_S``. С 0.7.369 тот же срок у DeepSeek и других
#: OpenAI-совместимых провайдеров таблицы (``catalog.build_provider``): 28.12.2026 вызов DeepSeek на роботе шёл 42 с.
FIRST_CHUNK_TIMEOUT_S: float = 10.0


class FirstChunkTimeoutError(_ProviderTimeoutError):
    """Провайдер молчит дольше first-chunk-гуарда (issue #2939).

    Подкласс :class:`rob_box_llm.errors.TimeoutError`, чтобы health-цепочка по-прежнему
    считала его транзиентным, — но СВОИ ретраи на нём не делаем:
    молчащий провайдер за следующие 10 с не оживёт, а бюджет хода
    (сравним с бюджетом фразы STT #2767 — 20 с) уйдёт на ожидание
    вместо фолбека на следующий провайдер. Общий для MiniMax и DeepSeek (0.7.369).
    """


def _swallow_result(task: "asyncio.Future[Any]") -> None:
    if not task.cancelled():
        task.exception()


async def await_with_deadline(awaitable: Awaitable[Any], timeout_s: float) -> Any:
    """Дождаться ``awaitable`` не дольше ``timeout_s`` секунд.

    По дедлайну — ``asyncio.TimeoutError`` сразу, без ожидания, пока
    отменённая задача остановится. Отмена самого вызывающего тоже
    отменяет задачу (без ожидания).
    """
    task = asyncio.ensure_future(awaitable)
    try:
        done, _pending = await asyncio.wait({task}, timeout=timeout_s)
    except BaseException:
        task.cancel()
        task.add_done_callback(_swallow_result)
        raise
    if task in done:
        return task.result()
    task.cancel()
    task.add_done_callback(_swallow_result)
    raise asyncio.TimeoutError(f"no result within {timeout_s:.1f}s")
