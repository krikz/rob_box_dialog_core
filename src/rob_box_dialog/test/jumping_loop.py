"""Петля asyncio, чьи часы прыгают к ближайшему таймеру: минуты сцены идут миллисекунды, а время в тесте точное и не
зависит от того, чем занята машина. Не для сцен, где ход ждёт другой поток (заказ песни ищет её в библиотеке потоком):
петля поток не видит и прыгнула бы мимо него."""

import asyncio


class JumpingLoop(asyncio.SelectorEventLoop):
    """Готовых задач нет - часы сразу стоят на ближайшем таймере: ждать по-настоящему нечего."""

    now = 0.0

    def time(self):
        return self.now

    def _run_once(self):
        if not self._ready and self._scheduled:
            self.now = max(self.now, self._scheduled[0]._when)
        super()._run_once()


def jumping_run(work):
    """``asyncio.run`` на такой петле."""
    loop = JumpingLoop()
    try:
        return loop.run_until_complete(work)
    finally:
        loop.close()
